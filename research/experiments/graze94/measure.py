"""R94 bass transition screen. First assess the declared two seams and unchanged ranges."""
import argparse
import json
from pathlib import Path

import numpy as np

from research.experiments.level92.measure import VELOCITIES, level, sha, tone
from research.framework.native import Engine, Library

PEDAL = (0, 32, 64, 80, 96, 112, 127)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('trial', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    tests = unchanged = 0
    a = np.empty((2, len(PEDAL), len(VELOCITIES), 21, 3))
    with Engine(Library(args.base)) as old, Engine(Library(args.trial)) as new:
        for i, soft in enumerate(PEDAL):
            for j, velocity in enumerate(VELOCITIES):
                for key in range(21, 42):
                    x, y = [tone(p, key, velocity, soft) for p in (old, new)]
                    tests += 1
                    if soft <= 64 or not 29 <= key <= 40:
                        if x.tobytes() != y.tobytes():
                            raise ValueError(('unexpected change', key, velocity, soft))
                        unchanged += 1
                    a[:, i, j, key-21] = [level(x), level(y)]
    rows = []
    for i, soft in enumerate(PEDAL):
        step = np.diff(a[:, i], axis=2)
        other = abs(step[:, :, [k-22 for k in range(22, 42) if k not in (29, 41)], 1])
        absolute = np.median(np.abs(step), axis=1)
        row = dict(cc67=soft, other_max=other.max(axis=(1, 2)).round(5).tolist(),
                   absolute_median=absolute[:, [7, 19]].round(5).tolist(),
                   signed_steps=step[:, :, [7, 19]].round(5).tolist(),
                   median_delta=np.median(a[1, i, :, 8:20]-a[0, i, :, 8:20], axis=(0, 1)).round(5).tolist())
        rows.append(row)
        print(soft, absolute[:, [7, 19], 1].round(3).tolist(), row['other_max'], row['median_delta'])
    report = dict(reference=sha(args.base), trial=sha(args.trial), tests=tests, exact=unchanged,
                  v=VELOCITIES, pairs=[29, 41], rows=rows)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
