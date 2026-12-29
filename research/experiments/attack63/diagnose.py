"""R63. Separate upper-band partial regions from interstitial energy."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter
from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch


def frame(x, fs, key, a, b, width=1, *, estimate_floor=False):
    y = x[round(a*fs/1000):round(b*fs/1000)]
    hz = np.fft.rfftfreq(len(y), 1/fs)
    w = np.hanning(len(y))
    z = (abs(np.fft.rfft(y.T*w))**2).sum(axis=0) / (len(w)*np.sum(w*w))
    air = (hz >= 3500) & (hz < 8500)
    f = 440 * 2**((key-69)/12)
    stiff = np.exp(np.interp(key, [57, 69, 81, 93, 105, 117],
                             [-8.35, -7.202, -6.27, -5.16, -4.28, -3.68]))
    near = np.zeros_like(air)
    for n in range(1, 16):
        if n*f > 9100:
            break
        fn = f*n*np.sqrt((1+stiff*n*n)/(1+stiff))
        near |= abs(hz-fn) < width*max(110, .03*fn)
        if n == 2:  # include second-order extension
            near |= abs(hz-2*f) < width*max(110, .06*f)
    if estimate_floor:
        # 17 bins span ~378 Hz at 45 ms. Estimate the non-line spectrum
        # independently of tuning. This also retains broad resonances.
        floor = np.minimum(z, median_filter(z, size=17))
        return np.array([(z-floor)[air].sum(), floor[air].sum()])
    return np.array([z.sum(), z[air].sum(), z[air & near].sum(), z[air & ~near].sum()])


def measure(x, fs, k):
    a = frame(x, fs, k, 3, 48)
    s = frame(x, fs, k, 40, 120)
    b = frame(x, fs, k, 3, 48, .67)
    broad = frame(x, fs, k, 3, 48, estimate_floor=True)
    return np.r_[field.db(a)-field.db(s[0]), field.db(a[1])-field.db(a[0]),
                 field.db(s[1:])-field.db(s[0]), field.db(b[2:])-field.db(s[0]),
                 field.db(broad)-field.db(s[0]), 100*a[2]/a[1], 100*b[2]/a[1]]


NAMES = 'level air near off share body bodyNear bodyOff narrow other peaks floor fraction narrowFraction'.split()


def run(args):
    sources(args.sources)
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if e[1] >= 76]
    engines = list(map(Batch, args.dll))

    def one(e):
        name, key, v, path, sha = e
        if sha and field.sha(path) != sha:
            raise RuntimeError(path)
        fs, raw = field.read(path)
        goal = measure(field.align(fs, raw)[0], fs, key)
        rows = [goal]
        for model in engines:
            _, raw = model.tone(key, v)
            rows.append(measure(field.align(48000, raw)[0], 48000, key))
        return name, key, v, np.array(rows)
    with ThreadPoolExecutor(3) as pool:
        trials = list(pool.map(one, entries))
    out = {}
    for instrument in ('Plath', 'Iowa', 'BiVib'):
        for label, lo, hi, v0, v1 in [('main', 76, 99, 91, 127), ('edge', 76, 80, 91, 127),
                                      ('mid', 81, 90, 91, 127), ('top', 91, 99, 91, 127),
                                      ('tip', 100, 108, 91, 127), ('lighter', 76, 99, 1, 90),
                                      ('tipLight', 100, 108, 1, 90)]:
            subset = [r for i, k, v, r in trials if i == instrument and lo <= k <= hi and v0 <= v <= v1]
            if not subset:
                continue
            x = np.array(subset)
            err = x[:, 1:] - x[:, :1]
            name = instrument+'-'+label
            a = out[name] = {'n': len(subset)}
            for key, val in [('mean', x.mean(0)), ('bias', err.mean(0)), ('mae', abs(err).mean(0)),
                             ('positive', (err > 0).sum(0)),
                             ('closer', (abs(err) < abs(err[:, :1])).sum(0))]:
                a[key] = dict(zip(NAMES, val.T.round(4).tolist()))
            print(name, len(x), err.mean(0)[0].round(1), x.mean(0)[:, -2].round())
    args.output.write_text(json.dumps(out, ensure_ascii=False, separators=(',', ':'))+'\n', encoding='utf8')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sources', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('dll', nargs='+', type=Path)
    run(p.parse_args())
