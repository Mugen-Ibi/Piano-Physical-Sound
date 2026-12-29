"""Separate room cross terms and test a common extra path, no instrument retuning."""
import argparse
import json
from contextlib import ExitStack
from pathlib import Path

import numpy as np

from research.experiments.level92.measure import sha, tone
from research.framework.native import Engine, Library

TESTS = [(0, v) for v in (1, 13, 32, 78, 120)] + [(127, v) for v in (5, 32, 78)]
UPPER = [52, 59, 67, 71, 98]


def score(original, proposed):
    old, new = [np.diff(np.array(x)) for x in (original, proposed)]
    largest = int(np.argmax(abs(new)))
    jumps = np.flatnonzero((abs(new) > 5) & (abs(new)-abs(old) >= 1))
    pts = np.unique(np.r_[np.array(UPPER)-22, jumps, largest])
    return dict(max_pitch=largest+22, p95=np.percentile([abs(old), abs(new)], 95, axis=1).round(5).tolist(),
                jumps=(jumps+22).tolist(),
                pairs={int(i+22): [round(float(old[i]), 5), round(float(new[i]), 5)] for i in pts})


def power(x):
    return np.mean(x[960:] ** 2)


def capture(lib, alt=None):
    with ExitStack() as stack:
        room = [stack.enter_context(Engine(lib)) for _ in range(3)]
        for instrument, setting in zip(room, [0., .5, 1.]):
            instrument.set_parameters(room=setting)
        if alt is not None:
            target = stack.enter_context(Engine(alt))
        lines = []
        for soft, velocity in TESTS:
            gain = .5 if velocity == 120 else 1.
            for p in room:
                p.set_parameters(gain=gain)
            if alt is not None:
                target.set_parameters(gain=gain)
            peak = error = 0.
            old, new, cross = [], [], {}
            for key in range(21, 109):
                dry, half, full = [tone(p, key, velocity, soft, 9600).astype(float) for p in room]
                wet = full-dry
                error = max(error, float(np.max(abs(dry+.5*wet-half))))
                peak = max(peak, *(float(np.max(abs(y))) for y in (dry, half, full)))
                if alt is None:
                    trial = dry.copy()
                    trial[48:] += wet[:-48]
                else:
                    trial = tone(target, key, velocity, soft, 9600).astype(float)
                peak = max(peak, float(np.max(abs(trial))))
                if peak >= .68 or error > 2.e-6:
                    raise ValueError((soft, velocity, key, peak, error))
                old.append(10*np.log10(power(full)))
                new.append(10*np.log10(power(trial)))
                if key in (51, 52, 58, 59, 70, 71):
                    rel = power(wet)/power(dry)
                    inter = 2*np.mean((dry*wet)[960:])/power(dry)
                    cross[key] = np.round([rel, inter, 10*np.log10(1+rel+inter)], 6).tolist()
            row = score(old, new)
            print(soft, velocity, row['pairs'][59], row['pairs'][row['max_pitch']], row['jumps'], flush=True)
            lines.append(dict(soft=soft, velocity=velocity, gain=gain, peak=peak, max_error=error,
                              levels=np.array([old, new]).round(5).tolist(), terms=cross, summary=row))
        return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--alt', type=Path)
    args = parser.parse_args()
    report = dict(base=sha(args.library), trial=sha(args.alt) if args.alt else 'wet+48',
                  rows=capture(Library(args.library), Library(args.alt) if args.alt else None))
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
