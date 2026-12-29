"""Attribute adjacent-key levels to source and radiation. 0.9 control, no recordings."""
import argparse
import ctypes
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.framework.native import Engine, Event, Library

RATE = 48000
CASES = [(29, 127), (59, 0), (71, 64)]
VELOCITIES = (1, 5, 13, 32, 56, 78, 100, 120)
CONTROLS = {'normal': (0, {}), 'dry': (0, {'room': 0.}), 'noPlate': (0, {'plate': 0.}),
            'direct': (0, {'plate': 0., 'room': 0.}), 'no247': (1, {}), 'no496': (2, {}),
            'neither': (3, {}), 'noBody': (4, {}), 'noTrim': (8, {}), 'noShift': (16, {}),
            'noTrimOrShift': (24, {})}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def tone(engine, k, v, soft, frames=28800):
    engine.reset()
    x = engine.render(frames, [Event.cc(0, 67, soft), Event.on(0, k, v)])
    if not np.isfinite(x).all() or not np.any(x) or np.max(abs(x)) > .991:
        raise ValueError('Invalid tone')
    return x


def level(y):
    windows = np.split(y.astype(np.float64), [960, 9600])
    return np.array([10 * np.log10(np.mean(x*x)) for x in windows])


def ablate(lib, control):
    # Use only on a dedicated research build with no existing instances.
    switch = lib._lib.study92
    switch.argtypes = [ctypes.c_int]
    switch.restype = None
    switch(control)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('probe', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    lib = Library(args.probe)
    reference = Library(args.reference)
    data, n = {}, 0
    for name, (mode, params) in CONTROLS.items():
        ablate(lib, mode)
        data[name] = {}
        with Engine(lib) as piano, Engine(reference) as base:
            piano.set_parameters(**params)
            base.set_parameters(**params)
            for key, soft in CASES:
                levels = []
                for v in VELOCITIES:
                    pair = []
                    for k in (key-1, key):
                        y = tone(piano, k, v, soft)
                        if not mode and y.tobytes() != tone(base, k, v, soft).tobytes():
                            raise ValueError('Unmodified probe differs')
                        pair.append(level(y))
                        n += 1
                    levels.append(pair[1] - pair[0])
                data[name][str(key)] = np.array(levels).round(6).tolist()
        print(name, flush=True)
    report = dict(reference=sha(args.reference), control=sha(args.probe), cases=CASES,
                  v=VELOCITIES, tests=n, difference=data)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
