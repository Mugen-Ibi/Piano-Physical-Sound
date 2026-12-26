"""Repeated constant-velocity strokes, probe only. No time warping of the score.

Compare the first strike with later strikes *within* each recording.
Report a short-lag and a wide-lag stereo pressure correlation, the lag of the
best alignment and level changes on a fixed control grid. The template is
never transferred from the recording to the synthesis engine.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import butter, correlate, resample_poly, sosfiltfilt

import field_study as fs
import maps_study as ms

RATE = 32000
SEARCH = round(.025*RATE)
NARROW = round(.002*RATE)
BANDS = ((50, 300), (300, 1200), (1200, 4000), (4000, 11000), (50, 11000))
# Same 15 strikes under accelerando. The first three fit the listening pilot.
GROUPS = {'first3': (1, 3), 'middle': (3, 10), 'fast': (10, 15)}
WINDOWS = (('start', -.002, .038), ('release', .010, .090), ('held', .075, .175))


def meters(x):
    return float(fs.db(np.mean(x*x)))


def correlation(template, context, search=SEARCH):
    """Stereo normalized dot product, common lag, including polarity."""
    n = len(template)
    if (n <= 8 or search < NARROW or template.shape != (n, 2) or context.shape != (n+2*search, 2)
            or not np.isfinite(template).all() or not np.isfinite(context).all()):
        raise ValueError('invalid correlation windows')
    # Lag 0 corresponds to identical offsets from the two MIDI events.
    cross = sum(correlate(context[:, i], template[:, i], mode='valid', method='fft') for i in (0, 1))
    power = np.r_[0., np.cumsum((context*context).sum(axis=1))]
    denom = np.sqrt(np.maximum(0., power[n:]-power[:-n])*np.sum(template*template))
    coeff = np.clip(np.divide(cross, denom, out=np.zeros_like(cross), where=denom > 1.e-22), -1., 1.)
    # Avoid an artificial 25 ms lag for an all-zero or completely tied window.
    best = np.flatnonzero(coeff >= coeff.max()-1.e-10)
    pos = best[np.argmin(abs(best-search))]
    return dict(wide=float(coeff[pos]), narrow=float(np.max(coeff[search-NARROW:search+NARROW+1])),
                lag_ms=float((pos-search)*1000/RATE))


def extract(rate, x, notes, offset):
    if (len(notes) != 15 or len(set(n[2:] for n in notes)) != 1 or
            x.ndim != 2 or x.shape[1] != 2 or not np.isfinite(x).all() or
            not 32000 <= rate <= 192000 or not np.isfinite(offset)):
        raise ValueError('expected stereo accelerating repeats at one velocity')
    if rate != RATE:
        g = gcd(rate, RATE)
        x = resample_poly(x, RATE//g, rate//g, axis=0)
    result = {}
    for low, high in BANDS:
        y = sosfiltfilt(butter(3, (low, high), fs=RATE, btype='bandpass', output='sos'), x, axis=0)

        def window(origin, start, end, pad=0):
            center = round(origin*RATE)
            a, b = center + round(start*RATE)-pad, center + round(end*RATE)+pad
            if not 0 <= a < b <= len(y):
                raise ValueError('insufficient capture')
            return y[a:b]

        noise = meters(window(0., .110, .320))
        values = {}
        for label, start, end in (*WINDOWS, ('sensitivity', *WINDOWS[0][1:])):
            # First three attacks only. In the faster passages a 70 ms
            # shift could put the beginning of the next strike in the window.
            pad = round(.070*RATE) if label == 'sensitivity' else SEARCH
            origin = 1 if label == 'release' else 0
            first = window(notes[0][origin]+offset, start, end)
            level = meters(first)
            events = []
            for j, note in enumerate(notes):
                if label != 'start' and j >= 3:
                    break
                expected = note[origin]+offset
                context = window(expected, start, end, pad)
                power = meters(context[pad:-pad])
                corr = correlation(first, context, pad) if j else dict(wide=1., narrow=1., lag_ms=0.)
                lag = round(corr['lag_ms']*RATE/1000)
                aligned = meters(context[pad+lag:pad+lag+len(first)])
                events.append({k: round(v, 6) for k, v in dict(**corr, snr=power-noise,
                                level=power, change=power-level, aligned_change=aligned-level).items()})
            values[label] = events
        result[f'{low}-{high}'] = values
    return result


def fold(events, mask):
    # One observation per recording, per group and band.
    def array(key):
        return np.asarray([e[key] for e in events])[mask]
    return dict(wide=array('wide').mean(), narrow=array('narrow').mean(),
                lag_mae_ms=abs(array('lag_ms')).mean(), change=array('change').mean(),
                excursion=abs(array('change')).mean(), aligned_excursion=abs(array('aligned_change')).mean(),
                nearly_exact=(array('wide') > .95).mean())


def report(rows):
    if not rows:
        raise ValueError('empty set')
    buckets = defaultdict(list)
    for item in rows:
        for band, windows in item['real'].items():
            for label, ref in windows.items():
                test = item['test'][band][label]
                if len(test) != len(ref):
                    raise ValueError('different number of events')
                for group, (start, stop) in GROUPS.items():
                    if len(ref) < stop:
                        continue
                    # Eligibility depends only on the recording. Do not screen
                    # on spectral shape, model level or goodness of fit.
                    snr = np.array([x['snr'] for x in ref])
                    mask = (snr >= 10) & (snr[0] >= 10) & (np.arange(len(snr)) >= start)
                    mask[stop:] = False
                    if not mask.any():
                        continue
                    pair = fold(ref, mask), fold(test, mask)
                    buckets[(band, label, group)].append(pair)
    table = {}
    for (band, label, group), pairs in sorted(buckets.items()):
        values = dict(n=len(pairs))
        for metric in pairs[0][0]:
            data = np.asarray([[a[metric], b[metric]] for a, b in pairs])
            values[metric] = dict(mean=data.mean(axis=0).round(6).tolist(),
                                  median=np.median(data, axis=0).round(6).tolist(),
                                  mae=round(float(np.mean(abs(data[:, 1]-data[:, 0]))), 6))
        table.setdefault(band, {}).setdefault(label, {})[group] = values
    return table


def measure(folder, workers):
    raw = (folder/'results.json').read_bytes()
    manifest = json.loads(raw)
    split = manifest['split']
    if split not in ('dev', 'check') or manifest['version'] != 1:
        raise ValueError('unknown or reserved set')
    controls = {p.id: p for p in ms.inventory(['key']) if p.style == 'RE' and p.split == split}
    rows = [row for row in manifest['rows'] if row['style'] == 'RE']
    if len(controls) != len(rows) or set(controls) != {r['id'] for r in rows}:
        raise ValueError('expected all repeats in this split')

    def one(row):
        p = controls[row['id']]
        if (row['midi'] != p.hashes['mid'] or row['real'] != p.hashes['wav'] or
                row['keys'] != [n[2] for n in p.notes] or row['velocities'] != [n[3] for n in p.notes]):
            raise ValueError('input mismatch')
        data = dict(id=p.id, key=p.notes[0][2], velocity=p.notes[0][3],
                    pedal=p.pressed, flags=row['flags'], offsets_ms=row['offsets_ms'])
        for i, (what, base, key) in enumerate([('real', ms.maps.ROOT/p.group, 'real'),
                                               ('test', folder, 'synth')]):
            path = base/(p.id+'.wav')
            if fs.sha(path) != row[key]:
                raise ValueError('audio checksum mismatch')
            data[what] = extract(*fs.read(path, seconds=9), p.notes, row['offsets_ms'][i]/1000)
        return data

    with ThreadPoolExecutor(workers) as ex:
        details = list(ex.map(one, rows))
    return dict(version=1, split=split, engine=manifest['engine'], options=manifest['options'],
                search_ms=1000*SEARCH/RATE, sensitivity_ms=70., narrow_ms=1000*NARROW/RATE,
                source=sha256(raw).hexdigest(), rate=RATE, bands=BANDS, windows=WINDOWS, groups=GROUPS,
                summary=report(details), unflagged=report([d for d in details if not d['flags']]), rows=details)


def summarize(data):
    groups = dict(soft=lambda r: r['velocity'] < 48,
                  medium_loud=lambda r: r['velocity'] >= 48,
                  medium_loud_dry=lambda r: r['velocity'] >= 48 and not r['pedal'],
                  medium_loud_pedal=lambda r: r['velocity'] >= 48 and r['pedal'])
    results = {}
    for name, keep in groups.items():
        rows = [r for r in data['rows'] if keep(r)]
        if rows:
            results[name] = report(rows)['50-11000']
    return dict(**{k: v for k, v in data.items() if k not in ('rows', 'summary', 'unflagged')},
                all=data['summary'], unflagged=data['unflagged']['50-11000'], **results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--workers', type=int, default=2, choices=(1, 2, 3))
    parser.add_argument('--summary', action='store_true', help='omit individual events and retain intensity groups')
    args = parser.parse_args()
    result = measure(args.folder, args.workers)
    with args.out.open('x', encoding='utf8') as f:
        json.dump(summarize(result) if args.summary else result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    for band, windows in result['summary'].items():
        for key, row in windows.get('start', {}).items():
            print(band, key, row['n'], *[row[k]['mean'] for k in ('wide', 'lag_mae_ms', 'excursion')])
