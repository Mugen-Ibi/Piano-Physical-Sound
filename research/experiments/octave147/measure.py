"""R147. Octave partials in development recordings and native stereo output."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.fft import rfft

from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch

WINDOWS = ((.10, .88), (.88, 1.66))
LEVELS = (45, 78, 100)


def nominal(k):
    f = 440 * 2 ** ((k - 69) / 12)
    if k <= 45:
        b = 59e-6 * np.exp((.99764 if k < 33 else .47635) * ((k - 33)/12) ** 2)
    else:
        b = np.exp(np.interp((k-21)/12, np.arange(9),
                             [-8.74, -9.74, -9.262, -8.35, -7.202, -6.27, -5.16, -4.28, -3.68]))
    return f, b


def measure(k, rate, signal):
    f, b = nominal(k)
    for win, (a, z) in enumerate(WINDOWS):
        x = signal[round(rate*a):round(rate*z)]
        if len(x) < round((z-a)*rate)-1:
            raise ValueError("Window outside note")
        size = 2 ** int(np.ceil(np.log2(rate*2.5)))
        power = (np.abs(rfft(x*np.hanning(len(x))[:, None], n=size, axis=0))**2).sum(axis=1)
        step = rate/size
        scale = max(power.max(), 1e-28)
        logp = 10*np.log10(np.maximum(power/scale, 1e-15))
        for n in range(1, 9):
            # Center searches on the nominal dispersion, without fitted stretch.
            # Keep the band away from the other partials. Include unison splits.
            center = f*n*np.sqrt((1+b*n*n)/(1+b))
            span = min(.34*f, 5.0 + .043*center)
            if center+span >= min(16000, .38*rate):
                continue
            lo, hi = round((center-span)/step), round((center+span)/step)
            i = lo+np.argmax(power[lo:hi])
            offset = 0.
            div = logp[i-1]-2*logp[i]+logp[i+1]
            if div < 0:
                offset = .5 * (logp[i-1]-logp[i+1])/div
            peak = (i+np.clip(offset, -.5, .5))*step
            # An unresolved local cluster may contain several wires. Summarize
            # both the strongest peak and the power centroid of its neighbors.
            margin = max(2.8, .003*peak)
            first = max(lo, i-round(margin/step))
            last = min(hi, i+round(margin/step)+1)
            weights = power[first:last]
            centroid = step*(np.arange(first, last)@weights)/max(weights.sum(), 1e-28)
            contrast = logp[i]-np.percentile(logp[lo:hi], 25)
            good = logp[i] >= -42 and contrast >= 18 and abs(peak-center) < span-margin
            yield dict(win=win, n=n, peak=float(peak), centroid=float(centroid),
                       relative=float(logp[i]), contrast=float(contrast), ok=int(good))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('source', type=Path, help='Repository with development data')
    p.add_argument('library', type=Path)
    p.add_argument('folder', type=Path)
    p.add_argument('--test-only', action='store_true')
    args = p.parse_args()
    sources(args.source)
    renderer = Batch(args.library)
    args.folder.mkdir(parents=True, exist_ok=False)
    pairs = set()
    def write(items, name):
        writer = None
        count = 0
        with (args.folder/(name+'.csv')).open('x', newline='') as fp:
            for group, k, v, rate, sample in items:
                x, _, _ = field.align(rate, sample)
                for stats in measure(k, rate, x):
                    row = dict(group=group, key=k, v=v, **stats)
                    if writer is None:
                        writer = csv.DictWriter(fp, fieldnames=row.keys())
                        writer.writeheader()
                    writer.writerow(row)
                count += 1
        print(name, count, flush=True)

    def references():
        for split in ('dev', 'b1'):
            for name, k, v, path, digest in field.entries(split):
                if not 33 <= k <= 100 or (split == 'b1' and v not in LEVELS):
                    continue
                pairs.add((k, v))
                if args.test_only:
                    continue
                if digest is not None and field.sha(path) != digest:
                    raise RuntimeError("Recording failed its integrity check")
                yield name, k, v, *field.read(path, seconds=4)
    if args.test_only:
        list(references())
    else:
        write(references(), 'references')
    for k in range(33, 101):
        for velocity in LEVELS:
            pairs.add((k, velocity))

    def synthesis():
        for k, velocity in sorted(pairs):
            yield 'model', k, velocity, 48000, renderer.tone(k, velocity)[1]
    write(synthesis(), 'model')


if __name__ == '__main__':
    main()
