"""Two-window monotonicity and soft pedal continuity over every bichord control value."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.experiments.level92.measure import RATE, sha, tone
from research.framework.native import Engine, Library


def one_key(job):
    library, key = job
    x = np.empty((128, 127, 2))
    peak = 0.
    samples = sha256()
    with Engine(Library(library), RATE) as piano:
        for pedal in range(128):
            for velocity in range(1, 128):
                y = tone(piano, key, velocity, pedal, 9600)
                if pedal <= 64:
                    samples.update(y.tobytes())
                peak = max(peak, float(abs(y).max()))
                z = y.astype(np.float64)**2
                x[pedal, velocity-1] = 10*np.log10([z[:960].mean(), z[960:].mean()])
    if not np.all(np.isfinite(x)):
        raise ValueError('No excitation in one of the two windows')
    return key, samples.hexdigest(), peak, x


def worst(d, mode, axis):
    view = abs(d) if mode == 'abs' else d
    p = (np.argmin if mode == 'min' else np.argmax)(view)
    i, j, k = np.unravel_index(p, d.shape)
    return dict(delta_db=round(float(d[i, j, k]), 7), key=int(i+29), soft=int(j+(axis == 1)),
                velocity=int(k+1+(axis == 2)))


def summary(a, peak):
    c = dict(strikes=int(np.prod(a.shape[:-1])), peak=round(peak, 7))
    for band, y in zip(['onset', 'body'], np.moveaxis(a, -1, 0)):
        v, s = np.diff(y, axis=2), np.diff(y, axis=1)
        to_soft = y[:, -1]-y[:, 0]
        c[band] = dict(dip=worst(v, 'min', 2), inversions=int((v < 0).sum()), severe=int((v < -.05).sum()),
                       soft_step=worst(s, 'abs', 1), over_limit=int((abs(s) > .75).sum()),
                       pedal_increases=int((s > .05).sum()),
                       total_change_p0_p50_p100=np.percentile(to_soft, [0, 50, 100]).round(6).tolist())
    return c


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('base', type=Path)
    p.add_argument('trial', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--work', type=Path, help='Local arrays for review, separate from the result')
    p.add_argument('--workers', type=int, default=5)
    args = p.parse_args()
    data, peaks, hashes = {}, {}, {}
    with ProcessPoolExecutor(args.workers) as pool:
        jobs = {pool.submit(one_key, (lib, k)): name for k in range(29, 41)
                for name, lib in [('J', args.base), ('graze', args.trial)]}
        for job in as_completed(jobs):
            group = jobs[job]
            key, fingerprint, peak, a = job.result()
            hashes.setdefault(group, {})[key] = fingerprint
            peaks[group] = max(peaks.get(group, 0), peak)
            data.setdefault(group, np.empty((12, 128, 127, 2)))[key-29] = a
            print(group, key, peak, flush=True)
    if hashes['J'] != hashes['graze']:
        raise ValueError('Half and unshifted pedal must be bit-identical')
    delta = data['graze']-data['J']
    windows = [np.percentile(x[:, -1], [0, 50, 100]).round(5).tolist() for x in np.moveaxis(delta, -1, 0)]
    result = dict(base=sha(args.base), trial=sha(args.trial), exact_through_64=hashes['J'],
                  full_change=windows, old=summary(data['J'], peaks['J']), new=summary(data['graze'], peaks['graze']))
    if args.work:
        with args.work.open('xb') as f:
            np.savez(f, **data)
    with args.out.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, indent=1, allow_nan=False, sort_keys=True)
        f.write('\n')
    print(result['new'])


if __name__ == '__main__':
    main()
