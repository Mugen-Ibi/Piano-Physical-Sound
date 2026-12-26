"""Private non-commercial research only: BiVib 0.9.1, CC BY-NC-SA 4.0.

Papetti, Avanzini and Fontana, https://zenodo.org/records/2573232.
Read only the relevant solid blocks. No recording enters the instrument or install.
Requires py7zr 1.1.5 only for reading two pinned archive header regions.
"""
import argparse
from hashlib import sha256
import io
import itertools
import json
import lzma
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
import zlib

ROOT = Path(__file__).resolve().parents[1] / 'build-rd-ref/bivib'
BASE = 'https://zenodo.org/records/2573232/files/Grand.7z.'
SIZE, PART = 17923259216, 700000000
HEAD = 'f0d51bcf9bedc150e011adc6700cbb4d1fcccd7f42a3e4cf0ad2881244c153b1'
TAIL = '11d62e92686e7a94856c282027ef161f192a4c6b39e7b156d370e6bdb1c74c7e'
OPEN = 'Grand/binaural samples/grand-open/'
NOTES = 'C C# D D# E F F# G G# A A# B'.split()


def part_at(p):
    v, start = divmod(p, PART)
    size = min(PART, SIZE-v*PART)
    return BASE + f'{v+1:03}', start, size


def get(p, n, path, fetch):
    if not path.exists():
        if not fetch:
            raise FileNotFoundError(f'{path} absent. Read docs/rd07/bivib.md before --fetch.')
        url, a, size = part_at(p)
        expected = f'bytes {a}-{a+n-1}/{size}'
        for attempt in range(5):
            try:
                request = Request(url, headers={'Range': f'bytes={a}-{a+n-1}'})
                with urlopen(request, timeout=120) as response:
                    if response.status != 206 or response.headers.get('Content-Range') != expected:
                        raise ValueError(f'Expected {expected}, received {response.headers.get("Content-Range")}')
                    data = response.read(n+1)
                    if len(data) != n:
                        raise OSError('Incomplete transfer')
                tmp = path.with_suffix('.tmp')
                tmp.write_bytes(data)
                tmp.replace(path)
                return data
            except OSError as err:
                print(err, url, expected, flush=True)
                if attempt == 4 or getattr(err, 'code', 0) in (401, 403, 404):
                    raise
                time.sleep(max(2**(attempt+1), int(getattr(err, 'headers', {}).get('Retry-After', 0))))
    if path.stat().st_size != n:
        raise ValueError(f'Incorrect length: {path}')
    return path.read_bytes()


class Index(io.RawIOBase):
    def __init__(self, fetch):
        self.head = get(0, 64, ROOT/'header.bin', fetch)
        self.tail = get(SIZE-131072, 131072, ROOT/'tail.bin', fetch)
        if sha256(self.head).hexdigest() != HEAD or sha256(self.tail).hexdigest() != TAIL:
            raise ValueError('Unexpected archive metadata. Recheck dataset version.')
        self.pos = 0

    def tell(self):
        return self.pos

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, p, whence=0):
        self.pos = [0, self.pos, SIZE][whence] + p
        return self.pos

    def read(self, n=-1):
        p = self.pos
        self.pos = SIZE if n < 0 else min(p+n, SIZE)
        if 0 <= p <= 64 and self.pos <= 64:
            return self.head[p:self.pos]
        if p >= SIZE-len(self.tail):
            return self.tail[p-SIZE+len(self.tail):self.pos-SIZE+len(self.tail)]
        raise ValueError('Unexpected access outside header')


def parse(name):
    match = re.fullmatch(r'([A-G]#?)([0-8])_(\d+)_(\d+)\.wav', name)
    if not match:
        raise ValueError(name)
    note, octv, lo, hi = match.groups()
    key = (int(octv)+1)*12 + NOTES.index(note)
    vel = int(lo)
    if key not in range(21, 109) or vel not in range(12, 112, 11) or int(hi) != (127 if vel == 111 else vel+10):
        raise ValueError(name)
    return key, vel


def blocks(fetch):
    import py7zr
    with py7zr.SevenZipFile(Index(fetch), mode='r') as z:
        jobs = (f for f in z.files if not f.is_directory)
        folders = itertools.groupby(jobs, key=lambda f: id(f.folder))
        offset = 32
        for i, ((_, files), length) in enumerate(zip(folders, z.header.main_streams.packinfo.packsizes, strict=True)):
            group = list(files)
            if any(f.filename.startswith(OPEN) for f in group):
                coders = [(c['method'], c['properties']) for c in group[0].folder.coders]
                if coders != [(b'!', b'\x18'), (b'\x03', b'\x05')]:
                    raise ValueError(f'Unexpected codecs in block {i}')
                yield i, offset, length, [(f.filename, f.uncompressed, f.crc32) for f in group]
            offset += length


def segments(start, size, fetch):
    end = start + size
    while start < end:
        _, rel, vol = part_at(start)
        n = min(end-start, vol-rel, 32*1024*1024)
        print(f'  {start} + {n}', flush=True)
        yield get(start, n, ROOT/f'chunk-{start}.bin', fetch)
        start += n


def extract(job, fetch):
    number, start, length, group = job
    print(f'Block {number} from {start}, {length} bytes', flush=True)
    dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW, filters=[
        {'id': lzma.FILTER_DELTA, 'dist': 6},
        {'id': lzma.FILTER_LZMA2, 'dict_size': 1 << 24}])
    packed = iter(segments(start, length, fetch))
    checksum = sha256()
    rows = []
    for name, size, crc in group:
        if not 0 < size <= 32*1024*1024:
            raise ValueError('Unexpected item size')
        raw = bytearray()
        while len(raw) < size:
            block = next(packed) if dec.needs_input else b''
            checksum.update(block)
            raw.extend(dec.decompress(block, max_length=size-len(raw)))
        if zlib.crc32(raw) != crc:
            raise ValueError(f'Block {number}, CRC mismatch at {name}')
        if not name.startswith(OPEN):
            continue
        k, v = parse(name[len(OPEN):])
        if raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
            raise ValueError(name)
        path = ROOT/'open'/f'{k}-{v}.wav'
        if not path.exists():
            tmp = path.with_suffix('.tmp')
            tmp.write_bytes(raw)
            tmp.replace(path)
        elif path.read_bytes() != raw:
            raise ValueError(f'Cached file changed: {path}')
        rows.append(dict(key=k, velocity=v, original=name, sha256=sha256(raw).hexdigest()))
    if not dec.eof and dec.decompress(next(packed, b''), max_length=1):
        raise ValueError('Trailing output')
    if not dec.eof or dec.unused_data or next(packed, None) is not None:
        raise ValueError('Trailing or incomplete compressed data')
    return dict(block=number, packed_sha256=checksum.hexdigest(), files=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch', action='store_true')
    parser.add_argument('--index', action='store_true')
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT/'open').mkdir(exist_ok=True)
    jobs = list(blocks(args.fetch))
    if args.index:
        print([(i, size, sum(name.startswith(OPEN) for name, *_ in group)) for i, _, size, group in jobs])
        return
    results = []
    for job in jobs:
        record = ROOT/f'block-{job[0]}.json'
        if record.exists():
            info = json.loads(record.read_text(encoding='utf-8'))
            for row in info['files']:
                k, v = row['key'], row['velocity']
                if sha256((ROOT/'open'/f'{k}-{v}.wav').read_bytes()).hexdigest() != row['sha256']:
                    raise ValueError('Decoded recording changed')
        else:
            info = extract(job, args.fetch)
            record.write_text(json.dumps(info, indent=2)+'\n', encoding='utf-8')
        results.extend(info['files'])
    if sorted((r['key'], r['velocity']) for r in results) != list(itertools.product(range(21, 109), range(12, 112, 11))):
        raise ValueError('incomplete set')
    digest = sha256(''.join(r['sha256'] for r in results).encode('ascii')).hexdigest()
    print(f'verified {len(results)} isolated notes, ordered SHA256 {digest}')


if __name__ == '__main__':
    main()
