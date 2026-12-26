"""Check the native oscillator output independent of the product's PCM writer.

A05 stress control. Each digest covers one ordered 88-key sweep. Read the
case label and rerun with a local dump to identify changed keys.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.framework.native import Engine, Event, Library
from research.framework.provenance import digest, write_new

RATES = (44100, 48000, 88200, 96000)
STRIKES = ((1, 0, 0), (12, 127, 0), (32, 127, 127), (64, 64, 64),
           (76, 127, 0), (111, 0, 0), (127, 0, 127))


def sweep(p, rate, velocity, pedal, soft):
    h = sha256()
    length = rate // 5
    x = np.empty((length, 2), np.float32)
    peak = 0.
    for key in range(21, 109):
        p.reset()
        events = [Event.cc(0, 64, pedal), Event.cc(1, 67, soft), Event.on(31, key, velocity),
                  Event.off(length//4, key), Event.on(length//3 + 1, key, 128 - velocity),
                  Event.cc(length//2 + 5, 64, 127 - pedal), Event.off(3*length//4, key)]
        p.process_into(x, events)
        high = float(np.max(np.abs(x)))
        if not 0 < high <= 1:
            raise ValueError(f'Non-finite, silent or clipped {key} {velocity}')
        peak = max(high, peak)
        h.update(x)
    return dict(hz=rate, velocity=velocity, pedal=pedal, soft=soft, sha256=h.hexdigest(),
                peak=peak, frames=length*88)


def run(path):
    lib = Library(path)
    rows = []
    for backend in ('sse2', 'avx2'):
        if backend not in lib.backends():
            continue
        for rate in RATES:
            with Engine(lib, rate, backend) as model:
                for cond in STRIKES:
                    rows.append(dict(backend=backend, **sweep(model, rate, *cond)))
            print(backend, rate, len(rows), flush=True)
    return dict(schema=1, version=lib.version_text, library=digest(path), fixture=digest(Path(__file__)),
                buffers=len(rows)*88, frames=sum(row['frames'] for row in rows), sweeps=rows)


def compare(reference, candidate):
    if reference['schema'] != candidate['schema'] or reference['fixture'] != candidate['fixture']:
        raise ValueError('Different control versions')
    if reference['sweeps'] != candidate['sweeps']:
        a, b = reference['sweeps'], candidate['sweeps']
        bad = [(x['backend'], x['hz'], x['velocity']) for x, y in zip(a, b) if x != y]
        raise ValueError(f'Changed sweeps {bad} sizes {len(a)}, {len(b)}')
    print('Exact float32 buffers', candidate['buffers'], 'frames', candidate['frames'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--compare', type=Path)
    a = parser.parse_args()
    if a.output.exists():
        parser.error('Use a new output')
    result = run(a.library)
    write_new(a.output, result)
    if a.compare:
        compare(json.loads(a.compare.read_bytes()), result)
