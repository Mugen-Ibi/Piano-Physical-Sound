"""All 127 velocities across the changes and two adjacent unchanged keys."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import sosfiltfilt

from research.framework.native import Engine
from .collect import field
from .transition_energy import FILTER, level


def extreme(values, maximum=True):
    best = np.argmax if maximum else np.argmin
    k, v = np.unravel_index(best(values), values.shape)
    return dict(key=int(k)+64+int(maximum), velocity=int(v)+1+int(not maximum),
                db=round(float(values[k, v]), 6))


def scan(dll):
    windows = [(0, 8), (3, 48), (40, 120)]
    with Engine(dll) as engine:
        def measure(k):
            raw = np.stack([engine.tone(k, v, .2) for v in range(1, 128)])
            filtered = sosfiltfilt(FILTER, raw, axis=1)
            return np.stack([level(filtered, a, b)[:, 0] for a, b in windows])
        return np.stack([measure(k) for k in range(64, 81)], axis=1)


def summarize(data, reference):
    result = []
    for x, base in zip(data, reference, strict=True):
        jumps = abs(np.diff(x, axis=0))
        steps = np.diff(x, axis=1)
        residual = abs(np.diff(x-base, axis=0))
        result.append(dict(inversions=int((steps < 0).sum()), min_step=extreme(steps, False),
                           max_jump=extreme(jumps), max_change_in_jump=extreme(residual),
                           p95_jump_db=round(float(np.percentile(jumps, 95)), 6)))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs=4, metavar='dll')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    values = [scan(dll) for dll in args.libraries]
    result = dict(sha=[field.sha(dll) for dll in args.libraries],
                  levels=[summarize(d, values[0]) for d in values])
    with args.output.open('x', encoding='utf8') as out:
        json.dump(result, out, allow_nan=False, separators=(',', ':'))
        out.write('\n')
