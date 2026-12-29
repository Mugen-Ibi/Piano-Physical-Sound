"""Check if steps move to nearby pitches. Run only in the isolated R92 build."""
import argparse
import json
from pathlib import Path

import numpy as np

from research.experiments.level92.measure import CONTROLS, VELOCITIES, ablate, level, sha, tone
from research.framework.native import Engine, Library

BANDS = {
    'bass': (21, 41, ['normal', 'noTrim', 'noShift', 'noTrimOrShift']),
    'middle': (52, 76, ['normal', 'dry', 'no247', 'no496', 'noBody']),
}
SHIFT = (0, 64, 127)


def summary(a, first, last, key):
    steps = np.diff(a, axis=-2)
    # levels are indexed by pedal, velocity, key, time window
    part = steps[:, :, :, 1]
    print(key, 'max |step| (dB) and upper pitch per pedal')
    for pedal, block in zip(SHIFT, part):
        v, k = np.unravel_index(np.argmax(abs(block)), block.shape)
        print(pedal, round(float(block[v, k]), 3), first+1+k, VELOCITIES[v])
    totals = np.abs(steps).reshape(-1, 3)
    return dict(keys=[first, last], abs_med=np.round(np.median(totals, 0), 5).tolist(),
                abs_p95=np.round(np.percentile(totals, 95, axis=0), 5).tolist(),
                abs_max=np.round(totals.max(axis=0), 5).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reference', type=Path)
    parser.add_argument('probe', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    lib = Library(args.probe)
    base = Library(args.reference)
    data, n, checked = {}, 0, 0
    for band, (first, last, names) in BANDS.items():
        data[band] = {}
        for name in names:
            flag, settings = CONTROLS[name]
            ablate(lib, flag)
            a = np.empty((len(SHIFT), len(VELOCITIES), last-first+1, 3))
            with Engine(lib) as trial, Engine(base) as control:
                trial.set_parameters(**settings)
                control.set_parameters(**settings)
                for i, soft in enumerate(SHIFT):
                    for j, velocity in enumerate(VELOCITIES):
                        for k in range(first, last+1):
                            x = tone(trial, k, velocity, soft)
                            if not flag:
                                if x.tobytes() != tone(control, k, velocity, soft).tobytes():
                                    raise ValueError('Unmodified probe differs')
                                checked += 1
                            a[i, j, k-first] = level(x)
                            n += 1
            info = summary(a, first, last, name)
            info['levels'] = a.round(5).tolist()
            data[band][name] = info
    report = dict(reference=sha(args.reference), control=sha(args.probe), v=VELOCITIES,
                  cc67=SHIFT, tests=n, checked=checked, data=data)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
