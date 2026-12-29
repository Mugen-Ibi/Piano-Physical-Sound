
"""Extract only the allowed non-musical key tests in the MAPS close upright archive.

V. Emiya, R. Badeau & B. David. MAPS 0.5, CC BY-NC-SA 2.0 France.
Requires HTTP byte ranges. Never reads the MUS section, even for indexing.
Use only for local, non-commercial study. See docs/rd07/maps.md.
"""
import argparse
from collections import Counter
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import struct
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]/'build-rd-ref/maps'
URL = 'https://amubox.univ-amu.fr/public.php/dav/files/iNG0xc5Td1Nv4rR/ENSTDkCl.zip'
INDEX = 'acd601c745b1e9fd082ac863bc17c841cae6bc858378b6e459c9a0e4486827f9'
SIZE, CENTRAL = 2327982403, 2326383496
REGIONS = {'key': (37883054, 218657393), 'random': (1511532919, 1809144670)}
KEY = re.compile(r'MAPS_ISOL_(NO|RE|ST)_([PMF])_S([01])_M(\d+)_ENSTDkCl\.(mid|txt|wav)')
CHORD = re.compile(r'MAPS_RAND_P([2-7])_M(21-108|36-95)_I(32-96|60-68)_S([01])_n(\d+)_ENSTDkCl\.(mid|txt|wav)')


def authorized(start, stop):
    # End-exclusive byte ranges. No fallback to full-archive download.
    return any(lo <= start < stop <= hi for lo, hi in [*REGIONS.values(), (CENTRAL, SIZE)])


def request(start, stop):
    if not authorized(start, stop):
        raise ValueError('Unexpected archive region')
    target = f'bytes {start}-{stop-1}/{SIZE}'
    query = Request(URL, headers={'Range': f'bytes={start}-{stop-1}', 'X-Requested-With': 'XMLHttpRequest'})
    for i in range(4):
        try:
            with urlopen(query, timeout=180) as stream:
                if stream.status != 206 or stream.headers.get('Content-Range') != target:
                    raise ValueError('Provider no longer supports this exact byte range')
                raw = stream.read(stop-start+1)
                if len(raw) != stop-start:
                    raise OSError('Truncated archive region')
                return raw
        except OSError as exc:
            if i == 3 or getattr(exc, 'code', 0) in (401, 403, 404):
                raise
            time.sleep(max(3*2**i, int(getattr(exc, 'headers', {}).get('Retry-After', 0))))


def chunk(path, start, stop, fetch):
    if not path.exists():
        if not fetch:
            raise FileNotFoundError(f'{path} missing. Review docs/rd07/maps.md before --fetch.')
        print(f'Fetching [{start}, {stop})', flush=True)
        data = request(start, stop)
        tmp = path.with_suffix('.tmp')
        tmp.write_bytes(data)
        tmp.replace(path)
    if path.stat().st_size != stop-start:
        raise ValueError(f'Unexpected length: {path}')
    return path.read_bytes()


def directory(fetch):
    # Pin the exact end record and central directory, including sizes and CRCs.
    path = ROOT/'cd.zip'
    data = chunk(path, CENTRAL, SIZE, fetch)
    if sha256(data).hexdigest() != INDEX:
        raise ValueError('Unexpected MAPS version')
    signature, _, _, _, count, n, p, trailing = struct.unpack('<4s4H2IH', data[-22:])
    if signature != b'PK\x05\x06' or n+p != SIZE-22 or p != CENTRAL or trailing or count != 11446:
        raise ValueError('Unexpected ZIP layout')
    return data


class Selection(io.RawIOBase):
    def __init__(self, index, start, end, fetch):
        self.index = index
        self.start = start
        self.end = end
        self.fetch = fetch
        self.block = 16*1024*1024
        self.pos = 0
        self.current = None
        self.buffer = None

    def tell(self):
        return self.pos

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, n, whence=0):
        self.pos = [0, self.pos, SIZE][whence] + n
        return self.pos

    def read(self, n=-1):
        p = self.pos
        end = SIZE if n < 0 else min(SIZE, p+n)
        if p >= CENTRAL:
            self.pos = end
            return self.index[p-CENTRAL:end-CENTRAL]
        if not self.start <= p <= end <= self.end:
            raise ValueError('Request outside the selected test subset')
        data = bytearray()
        while p < end:
            origin = self.start + ((p-self.start)//self.block)*self.block
            stop = min(self.end, origin+self.block)
            if origin != self.current:
                self.buffer = chunk(ROOT/f'part-{origin}.bin', origin, stop, self.fetch)
                self.current = origin
            data.extend(self.buffer[p-origin:min(stop, end)-origin])
            p = min(stop, end)
        self.pos = end
        return bytes(data)


def metadata(z, group):
    start, end = REGIONS[group]
    items = z.infolist()
    if not {start, end} <= {i.header_offset for i in items}:
        raise ValueError('Invalid offsets')
    table = {}
    for info in items:
        if not start <= info.header_offset < end or info.is_dir():
            continue
        name = info.filename.split('/')[-1]
        match = (KEY if group == 'key' else CHORD).fullmatch(name)
        prefix = 'ENSTDkCl/' + ('ISOL/' if group == 'key' else 'RAND/')
        if (not info.filename.startswith(prefix) or not match or name in table
                or not 0 < info.file_size < 4_000_000):
            raise ValueError(f'Unexpected item: {name}')
        table[name] = info
    for ext in ('mid', 'txt', 'wav'):
        if sum(name.endswith('.'+ext) for name in table) != (594 if group == 'key' else 1200):
            raise ValueError('Unexpected item count')
    return table


def materialize(group, fetch=False, index_only=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    source = Selection(directory(fetch), *REGIONS[group], fetch)
    with ZipFile(source) as z:
        items = metadata(z, group)
        print(group, Counter(name.split('_')[2] for name in items if name.endswith('.wav')))
        if index_only:
            return
        folder = ROOT/group
        folder.mkdir(exist_ok=True)
        hashes = {}
        for name, info in sorted(items.items(), key=lambda pair: pair[1].header_offset):
            data = z.read(info)  # verifies local name and CRC
            dest = folder/name
            if dest.exists():
                if dest.read_bytes() != data:
                    raise ValueError(f'Changed file: {dest}')
            else:
                tmp = dest.with_suffix('.tmp')
                tmp.write_bytes(data)
                tmp.replace(dest)
            hashes[name] = sha256(data).hexdigest()
        manifest = json.dumps(hashes, sort_keys=True, indent=1)+'\n'
        target = ROOT/(group+'.json')
        if target.exists() and target.read_text(encoding='utf8') != manifest:
            raise ValueError('Manifest changed')
        target.write_text(manifest, encoding='utf8')
        print(group, len(hashes), sha256(manifest.encode()).hexdigest())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('groups', nargs='+', choices=tuple(REGIONS))
    parser.add_argument('--index', action='store_true')
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    for group in args.groups:
        materialize(group, args.fetch, args.index)
