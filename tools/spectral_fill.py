"""Broadband energy between prominent peaks in short windows of matched piano notes.

Diagnostic only. Quartile density includes modal overlap, spectral leakage,
room returns and recording noise. It does not isolate a mechanical source.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import json
from pathlib import Path

import numpy as np
from scipy.fft import next_fast_len, rfft, rfftfreq
from scipy.signal import butter, sosfiltfilt

import band_decay
import field_study as field

BANDS = (60, 300, 1000, 1800, 3500, 6000, 10000, 14000)
FRAMES = ((0, 32), (32, 64), (64, 128), (128, 256), (280, 408), (456, 584))
PRE = (-94, -22)
REFERENCE = (20, 200)
METRICS = ('total', 'floor', 'fill')
REGIONS = ((21, 44), (45, 82), (83, 108), (21, 108))


@lru_cache(maxsize=64)
def plan(rate, size):
    n = next_fast_len(max(rate//4, size))
    wind = np.hanning(size)
    edges = np.searchsorted(rfftfreq(n, 1/rate), BANDS)
    return n, wind, n*(wind@wind), edges


def spectrum(rate, samples, reference):
    n, w, scale, edges = plan(rate, len(samples))
    # Stereo mean power, accounting for the unobserved negative frequencies.
    density = (abs(rfft(samples*w[:, None], n, axis=0))**2).sum(axis=1)/(scale*reference)
    total, floor = [], []
    for i, j in zip(edges, edges[1:]):
        values = density[i:j]
        total.append(values.sum())
        floor.append(np.quantile(values, .25)*(j-i))
    total, floor = field.db(total), field.db(floor)
    return np.array([total, floor, floor-total])


def measure(rate, samples, onset):
    if (not 32000 <= rate <= 192000 or samples.ndim != 2 or samples.shape[1] != 2
            or not np.isfinite(samples).all() or not np.isfinite(onset) or onset < 0):
        raise ValueError('Invalid input signal or onset')
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), samples, axis=0)
    first = round(rate*onset)

    def segment(pair):
        a, b = (first+round(rate*t/1000) for t in pair)
        if a < 0 or b > len(x):
            raise ValueError('Short signal')
        return x[a:b]

    ref = np.mean(segment(REFERENCE)**2)
    if ref < 1.e-15:
        raise ValueError('Insufficient level')
    background = None
    if first+round(rate*PRE[0]/1000) >= 0:
        background = spectrum(rate, segment(PRE), ref)[1].round(5).tolist()
    frames = [spectrum(rate, segment(window), ref) for window in FRAMES]
    return dict(frames=np.array(frames).round(5).tolist(), background=background)


def summarize(rows):
    if not rows:
        return {}
    real, old, new = (np.asarray([r[label]['frames'] for r in rows]) for label in ('real', 'old', 'new'))
    pre = np.array([r['real']['background'] or [np.nan]*(len(BANDS)-1) for r in rows])
    out = {}
    for i, (a, b) in enumerate(FRAMES):
        bands = {}
        for j, (lo, hi) in enumerate(zip(BANDS, BANDS[1:])):
            eligible = real[:, i, 1, j] >= pre[:, j]+10.
            values = {}
            for mode, mask in (('all', np.ones(len(rows), dtype=bool)), ('above', eligible)):
                if not mask.any():
                    values[mode] = {}
                    continue
                values[mode] = {metric: band_decay.stats(*(v[mask, i, k, j] for v in (real, old, new)))
                                for k, metric in enumerate(METRICS)}
            bands[f'{lo}-{hi}'] = values
        out[f'{a}-{b}'] = bands
    return out


def analyze(item):
    meta, real, old, new = item

    def load(pair, checksum):
        source, onset = pair
        if field.sha(source) != checksum:
            raise ValueError(f'Changed audio file {source}')
        return measure(*field.read(source), onset)

    return dict(**meta, real=load(real, meta['source']), old=load(old, meta['old_sha']),
                new=load(new, meta['new_sha']))


def report(before, after, maps=False, workers=3):
    meta, pairs = band_decay.paired(before, after, maps)
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(analyze, pairs))
    instruments = sorted({r['instrument'] for r in rows})
    summary = {}
    for name in instruments:
        group = [r for r in rows if r['instrument'] == name]
        summary[name] = {f'{lo}-{hi}': summarize([r for r in group if lo <= r['key'] <= hi])
                         for lo, hi in REGIONS}
    return dict(version=1, **meta, windows_ms=FRAMES, edges_hz=BANDS, background_ms=PRE,
                normalization_ms=REFERENCE, metrics=METRICS, summary=summary, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--maps', action='store_true')
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 9))
    args = parser.parse_args()
    result = report(args.before, args.after, args.maps, args.workers)
    with args.output.open('x', encoding='utf8') as fp:
        json.dump(result, fp, allow_nan=False, separators=(',', ':'))
        fp.write('\n')
    for name, regions in result['summary'].items():
        for region, frames in regions.items():
            if not frames:
                continue
            for frame in ('0-32', '128-256'):
                row = frames[frame]['1000-1800']['above'].get('fill')
                if row:
                    print(name, region, frame, row['n'], row['old_mae'], row['new_mae'])


if __name__ == '__main__':
    main()
