"""Independent strengths, held treble loss and carry-over in the bass transition exercises."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import sosfilt

from research.experiments.graze94.listen import paired
from research.experiments.level92.measure import sha, tone
from research.framework.native import Engine, Library
from research.tools.moonlight_review import K

VELOCITIES = (9, 25, 46, 69, 94, 115, 127)


def measure(rate, y):
    t = np.rint(rate*np.array([0., .02, .2, .6])).astype(int)
    def db(x):
        return 10*np.log10(np.mean(x*x))
    y = y.astype(np.float64)
    x = y[t[1]:t[2]]
    amp = abs(np.fft.rfft(x*np.hanning(len(x))[:, None], axis=0))**2
    f = np.fft.rfftfreq(len(x), 1/rate)
    brightness = 10*np.log10(amp[f > 2000].sum()/amp.sum())
    return [db(y[t[0]:t[1]]), db(x), db(y[t[2]:t[3]]), brightness]


def stats(x):
    return np.round(np.percentile(x, [0, 50, 100], axis=0), 5).tolist()


def grid(libs, rate):
    exact = tests = 0
    # The half-pedal and outside regions must remain sample-exact.
    a = np.empty((2, 3, len(VELOCITIES), 88, 4))
    with Engine(libs[0], rate) as x, Engine(libs[1], rate) as y:
        for i, soft in enumerate((0, 64, 127)):
            for j, v in enumerate(VELOCITIES):
                for k in range(21, 109):
                    n = round(rate*(.6 if 28 <= k <= 41 else .205))
                    u, w = [tone(p, k, v, soft, n) for p in (x, y)]
                    if soft <= 64 or not 29 <= k <= 40:
                        if u.tobytes() != w.tobytes():
                            raise ValueError((k, soft, v, rate))
                        exact += 1
                    tests += 1
                    a[:, i, j, k-21] = [measure(rate, u), measure(rate, w)]
    # 200-600 ms is used only around the two transitions (keys 28..41).
    b = a[:, 2, :, 7:21]
    jumps = np.diff(b, axis=2)
    edge = [stats(b[1, :, i+1, 1]-b[0, :, i+1, 1]) for i in (0, 11)]
    rows = []
    for i in (0, 1):
        softening = a[i, 2, :, 8:20]-a[i, 0, :, 8:20]
        rows.append(dict(median_seam=np.median(abs(jumps[i][:, [0, 12]]), axis=0).round(6).tolist(),
                         soft_delta=stats(softening.reshape(-1, 4)),
                         soft_gets_brighter=int(np.sum(softening[:, :, 3] > 0))))
    return dict(rate=rate, paired=tests, exact=exact, changes_at_29_40=edge, by_version=rows)


def carry(libs):
    with Engine(libs[0]) as a, Engine(libs[1]) as b:
        pairs, gains = paired((a, b))
    readings = {}
    for name, signals in pairs.items():
        count, dt = (11, .249) if name in ('low', 'high') else (8, .164) if name == 'repeat' else (5, .51)
        starts = .04+np.arange(count)*dt
        z = sosfilt(K, signals, axis=1)
        by_note = [10*np.log10(np.mean(z[:, round(48000*(t+.02)):round(48000*(t+.155))]**2,
                                       axis=(1, 2))) for t in starts]
        readings[name] = dict(gain=gains[name], k_db=np.array(by_note).T.round(5).tolist())
    return readings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base', 'trial', 'out'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    libs = [Library(args.base), Library(args.trial)]
    result = dict(base=sha(args.base), trial=sha(args.trial), v=VELOCITIES, carry=carry(libs), rates=[])
    for rate in (44100, 48000, 96000):
        info = grid(libs, rate)
        print(rate, info['paired'], info['exact'], flush=True)
        result['rates'].append(info)
    with args.out.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
