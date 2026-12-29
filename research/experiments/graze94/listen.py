"""Render short studies of the two bass seams with both presentation orders."""
import argparse
import json
from pathlib import Path
import secrets

import numpy as np
import soundfile as sf

from research.experiments.level92.measure import RATE, sha
from research.framework.native import Engine, Event, Library

NAMES = ('low', 'high', 'triad', 'repeat', 'control')


def exercise(p, name):
    p.reset()
    events = [Event.cc(0, 67, 64 if name == 'control' else 127)]

    def on(t, key, v, gate):
        events.extend([Event.on(round(RATE*t), key, v), Event.off(round(RATE*(t+gate)), key)])

    if name in ('low', 'high'):
        start = 26 if name == 'low' else 38
        for i, offset in enumerate((0, 1, 2, 3, 4, 5, 4, 3, 2, 1, 0)):
            on(.04+i*.249, start+offset, 36, .207)
    elif name in ('triad', 'control'):
        # Parallel exercise, a tenth and fifth above the moving bass octave.
        events.append(Event.cc(0, 64, 48))
        for i, k in enumerate((28, 29, 30, 29, 28)):
            t = .04 + .51*i
            on(t, k, 49, .405)
            on(t+.005, k+12, 43, .398)
            on(t+.016, k+16, 46, .389)
            on(t+.022, k+19, 52, .39)
    elif name == 'repeat':
        events.append(Event.cc(0, 64, 96))
        for i in range(8):
            on(.04+i*.164, 36, 74, .1 if i < 7 else 1.26)
        events.append(Event.cc(round(2.58*RATE), 64, 0))
    else:
        raise ValueError(name)
    x = p.render(round(RATE*3.19), sorted(events, key=lambda e: e.frame))
    if not np.isfinite(x).all() or np.max(abs(x)) >= .68:
        raise ValueError('Check levels')
    return x.astype(np.float64)


def paired(engines):
    samples, gains = {}, {}
    for name in NAMES:
        y = np.stack([exercise(e, name) for e in engines])
        if (name == 'control') != np.array_equal(y[0], y[1]):
            raise ValueError('Expected only one identical control')
        gain = np.ones(2)
        if name == 'repeat':
            rms = np.sqrt(np.mean(y*y, axis=(1, 2)))
            gain *= min(rms)/rms
        gain *= .65/np.max(abs(gain[:, None, None]*y))
        samples[name] = y*gain[:, None, None]
        gains[name] = gain.tolist()
    return samples, gains


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('base', 'trial', 'dest'):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    args.dest.mkdir(parents=True)
    with Engine(Library(args.base)) as a, Engine(Library(args.trial)) as b:
        samples, gains = paired((a, b))
    reference = dict(base=sha(args.base), trial=sha(args.trial), gains=gains)
    for seat in ('A', 'B'):
        folder = args.dest/seat
        folder.mkdir()
        labels = [(n, i) for n in NAMES[:-1] for i in range(2)] + [('control', 0)]
        secrets.SystemRandom().shuffle(labels)
        reference[seat] = labels
        for j, (n, i) in enumerate(labels):
            for index, side in enumerate('LR'):
                sf.write(folder/f'{j+1}{side}.wav', samples[n][i ^ index], RATE, subtype='PCM_24')
    with (args.dest/'answer.json').open('x', encoding='utf8', newline='\n') as f:
        json.dump(reference, f, indent=1, allow_nan=False)
        f.write('\n')


if __name__ == '__main__':
    main()
