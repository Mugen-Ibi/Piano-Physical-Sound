"""Uninstrumented, byte-for-byte C ABI checks on both backends."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from research.framework.native import Engine, Event


def compare(base, candidate):
    digest = sha256()
    frames = blocks = 0

    def check(length, events):
        nonlocal frames, blocks
        a, b = (api.render(length, events) for api in (base, candidate))
        if (not np.isfinite(a).all() or a.tobytes() != b.tobytes() or
                base.state() != candidate.state()):
            raise ValueError((base.state(), frames, blocks))
        digest.update(a)
        frames += length
        blocks += 1

    for key in range(21, 109):
        for velocity in (1, 70, 127):
            base.reset()
            candidate.reset()
            check(3072, [Event.on(0, key, velocity), Event.off(1523, key)])
    for soft in (0, 1):
        base.reset()
        candidate.reset()
        for v in range(1, 128):
            events = [Event.cc(0, 67, (v * soft * 17) % 128)]
            events += [Event.on(0, key, v) for key in range(21, 109)]
            check(257, events)
        check(5500, [Event.cc(23, 123, 0)])
    for i in range(120):
        n = [1, 7, 31, 64, 192, 257, 480, 960][i % 8]
        events = [Event.cc(0, 64, i * 29 % 128), Event.cc(0, 66, (i % 2)*127)]
        if not i % 7:
            events.append(Event.cc(0, 120, 0))
        for j in range(24):
            k = 21 + (j * 19 + i * 5) % 88
            events.append(Event.on((n-1)*j//23, k, (i+j*13) % 127 + 1))
        check(n, events)
    return dict(blocks=blocks, frames=frames, pcm_sha256=digest.hexdigest())


def main(paths):
    rows = []
    for backend in ['avx2', 'sse2']:
        for rate in [44100, 48000, 88200, 96000]:
            with Engine(paths[0], rate, backend) as base, Engine(paths[1], rate, backend) as new:
                rows.append(dict(rate=rate, backend=backend, **compare(base, new)))
                print(rows[-1], flush=True)
    result = dict(dll_sha256=[sha256(Path(p).read_bytes()).hexdigest() for p in paths[:2]], checks=rows)
    Path(paths[2]).write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    main(sys.argv[1:])
