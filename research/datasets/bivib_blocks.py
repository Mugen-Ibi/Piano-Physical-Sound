"""Stage the pinned BiVib note blocks. Never extract WAV or compute features.

For unreliable links, validate smaller HTTP ranges before joining them into
the original 32 MiB cache files. The separate index and CRC checks in
research/tools/bivib.py are still required. Sources remain in build-rd-ref.
"""
import argparse
from dataclasses import dataclass
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
import time
from urllib.request import Request, urlopen

from research.tools import bivib


CHUNK = 32 << 20
SLICE = 8 << 20


@dataclass(frozen=True)
class Block:
    start: int
    size: int
    file: Path


def missing(archive):
    for _, start, size, _ in bivib.blocks(archive, False):
        end = start+size
        while start < end:
            _, offset, volume = archive.part_at(start)
            count = min(CHUNK, volume-offset, end-start)
            path = archive.root/f"chunk-{start}.bin"
            if not path.exists():
                yield Block(start, count, path)
            elif path.stat().st_size != count:
                raise ValueError(f"Wrong local block length {path}")
            start += count


def receive(archive, start, size, opener=urlopen):
    url, a, total = archive.part_at(start)
    if size < 1 or a+size > total:
        raise ValueError("Invalid archive range")
    last = a+size-1
    request = Request(url, headers={"Range": f"bytes={a}-{last}", "Accept-Encoding": "identity"})
    with opener(request, timeout=120) as r:
        if (r.status != 206 or r.headers.get("Content-Range") != f"bytes {a}-{last}/{total}"
                or r.headers.get("Content-Encoding", "identity") != "identity"):
            raise ValueError("Rejected unbounded or nonmatching response")
        data = r.read(size+1)
        if len(data) != size:
            raise OSError("Short or overlong body")
        return data, int(r.headers.get("X-RateLimit-Remaining", "50"))


def cache_piece(root, start, data):
    root.mkdir(exist_ok=True, parents=True)
    target = root/f"{start}-{len(data)}-{sha256(data).hexdigest()}.part"
    if target.exists():
        if data != target.read_bytes():
            raise ValueError("Different local bytes at a known digest")
        return
    # A partial write can never be mistaken for a verified range.
    scratch = target.with_suffix(f".{time.time_ns()}.pending")
    with scratch.open("xb") as f:
        f.write(data)
    scratch.rename(target)


def read_piece(root, start, size):
    files = list(root.glob(f"{start}-{size}-*.part"))
    if not files:
        return None
    if len(files) != 1:
        raise ValueError("Conflicting cached ranges")
    found = files[0]
    data = found.read_bytes()
    if len(data) != size or sha256(data).hexdigest() != found.stem.split("-")[-1]:
        raise ValueError(f"Damaged cache at {start}")
    return data


def combine(path, content, size):
    if len(content) != size:
        raise ValueError("Incomplete 32 MiB block")
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError("Different existing cache")
        return
    pending = path.with_suffix(f".{time.time_ns()}.pending")
    with pending.open("xb") as f:
        f.write(content)
    pending.rename(path)
    if path.read_bytes() != content:
        raise OSError("Local write verification failed")


def stage(archive, should_stop, *, fetch=receive, wait=time.sleep, limit=SLICE):
    if not 0 < limit <= CHUNK:
        raise ValueError("Invalid range size")
    todo = list(missing(archive))
    print("pending", len(todo), sum(b.size for b in todo), flush=True)
    cache = archive.root/"ranges"/archive.tail
    completed = 0
    for b in todo:
        block = bytearray()
        while len(block) < b.size:
            if should_stop():
                return False
            start = b.start+len(block)
            size = min(limit, b.size-len(block))
            data = read_piece(cache, start, size)
            if data is None:
                for attempt in range(6):
                    if should_stop():
                        return False
                    try:
                        data, remaining = fetch(archive, start, size)
                    except (OSError, IncompleteRead) as exc:
                        code = getattr(exc, "code", None)
                        if code in (400, 401, 403, 404, 416) or attempt == 5:
                            raise
                        info = getattr(exc, "headers", None) or {}
                        delay = max(int(info.get("Retry-After", 0)), 90 if code == 429 else 2**(attempt+2))
                        print("retry", start, code, type(exc).__name__, delay, flush=True)
                        wait(delay)
                        continue
                    if len(data) != size:
                        raise ValueError("Wrong range size after transport")
                    cache_piece(cache, start, data)
                    print("staged", start, size, remaining, flush=True)
                    wait(65 if remaining < 7 else 1)
                    break
            block.extend(data)
        combine(b.file, block, b.size)
        completed += 1
        print("block", completed, len(todo), b.start, b.size, sha256(block).hexdigest(), flush=True)
    if list(missing(archive)):
        raise ValueError("Still missing blocks")
    return True


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--instrument", choices=("grand", "upright"), required=True)
    cli.add_argument("--fetch", action="store_true", help="Require explicit access to the pinned public archive")
    cli.add_argument("--seconds", type=int, default=10800)
    cli.add_argument("--pause", type=Path)
    args = cli.parse_args()
    source = bivib.UPRIGHT if args.instrument == "upright" else bivib.GRAND
    if not args.fetch:
        blocks = list(missing(source))
        print("remaining", len(blocks), sum(b.size for b in blocks))
    else:
        end = time.monotonic()+args.seconds

        def stop():
            return time.monotonic() >= end or (args.pause and args.pause.exists())

        print("complete" if stage(source, stop) else "paused", flush=True)
