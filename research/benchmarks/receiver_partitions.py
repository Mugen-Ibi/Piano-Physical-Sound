"""Reproduce receiver retirement under timed pedal pulses. No playback."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.framework.native import Engine, Event, Library
from research.framework.render import schedule

KEYS = (21, 27, 34, 45, 60, 75, 81, 97, 108)
RATES = (44100, 48000, 96000)
PULSES = ((16, 26), (127, 2), (127, 17))


def strikes(rate, key, trial):
    on, off, cc = Event.on, Event.off, Event.cc

    def ms(t):
        return round(t * rate / 1000)

    if trial == 0:
        return [cc(0, 64, 127), on(0, key, 113), off(ms(110), key), cc(ms(140), 67, 94),
                on(ms(145), key, 26), cc(ms(210), 64, 48), off(ms(240), key), cc(ms(290), 67, 0),
                on(ms(340), key, 73), off(ms(500), key), cc(ms(610), 64, 0)]
    amount, width = PULSES[(trial - 1) // 2]
    events = [on(0, key, 127 if trial % 2 else 26), off(320, key)]
    for i in range(11):
        t = ms(15 + 73 * i)
        events.extend((cc(t, 64, amount), cc(t + ms(width), 64, 0)))
    return events


def run(case):
    lib, backend, rate = case
    counts, peak = [], 0.
    digest = sha256()
    with Engine(lib, rate, backend) as piano:
        for trial in range(7):
            different = 0
            for key in KEYS:
                ev = strikes(rate, key, trial)
                piano.reset()
                whole = schedule(piano, rate, ev)
                piano.reset()
                split = schedule(piano, rate, ev, chunk=257)
                if not (np.isfinite(whole).all() and np.isfinite(split).all() and np.any(whole)):
                    raise ValueError('Invalid render')
                different += whole.tobytes() != split.tobytes()
                peak = max(peak, float(np.max(np.abs(whole - split))))
                digest.update(whole.tobytes())
            counts.append(different)
    return dict(backend=backend, rate=rate, different=counts, peak=peak, sha256=digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    lib = Library(args.dll)
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(run, [(lib, b, r) for b in lib.backends() if b != 'auto' for r in RATES]))
    if not rows:
        raise RuntimeError('No supported backend')
    report = dict(library=sha256(args.dll.read_bytes()).hexdigest(), cases=rows)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, indent=2)
        f.write('\n')
    print(sum(sum(row['different']) for row in rows), '/', len(rows)*7*len(KEYS),
          'peak', max(row['peak'] for row in rows))


if __name__ == '__main__':
    main()
