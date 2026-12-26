"""R13. Level and early decay in fixed frequency bands.

Use completed field_study runs (dev/check) or maps_study ordinary notes.
Compare the very same recorded takes at both endpoints. Keep the signal
and noise windows separate, and report every pair before screening.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np

import field_study as field

EDGES = (20, 500, 2000, 4000, 8000, 16000)
TIMES = ((0, 20), (20, 80), (80, 180), (200, 400))
REFERENCE = (20, 180)
BACKGROUND = (-93, -23)


def power(x, rate):
    """Hann-weighted stereo band powers on the native time grid."""
    n = len(x)
    if n < 8 or not np.isfinite(x).all():
        raise ValueError('Short or nonfinite input')
    w = np.hanning(n)
    p = np.square(abs(np.fft.rfft(x.T*w))).sum(axis=0)/(n*(w@w))
    limits = np.searchsorted(np.fft.rfftfreq(n, 1/rate), EDGES)
    return np.array([p[u:v].sum() for u, v in zip(limits, limits[1:])])


def measure(rate, x, origin):
    if (x.ndim != 2 or x.shape[1] != 2 or rate < 32000 or
            not np.isfinite(origin) or origin < 0):
        raise ValueError('Invalid recording, sample rate or origin')
    start = round(rate*origin)
    if start + round(.4*rate) > len(x):
        raise ValueError('Missing late window')

    def window(a, b):
        return x[max(0, start+round(a*rate/1000)):max(0, start+round(b*rate/1000))]

    norm = power(window(*REFERENCE), rate).sum()
    if not np.isfinite(norm) or norm < 1.e-20:
        raise ValueError('Empty reference level')

    def db(y):
        return (10*np.log10(np.maximum(power(y, rate)/norm, 1.e-14))).tolist()

    pre = window(*BACKGROUND)
    return dict(level=[db(window(*t)) for t in TIMES],
                background=db(pre) if len(pre) >= .05*rate else None)


def _group(rows, note_range):
    lo, hi = note_range
    return [r for r in rows if lo <= r['key'] <= hi]


def stats(r, a, b):
    if not len(r):
        return {'n': 0}
    def avg(x):
        return round(float(np.mean(x)), 5)
    def med(x):
        return round(float(np.median(x)), 5)
    return {'n': len(r), 'real_median': med(r), 'old_median_bias': med(a-r),
            'new_median_bias': med(b-r), 'old_mae': avg(abs(a-r)),
            'new_mae': avg(abs(b-r)), 'change': avg(abs(b-r)-abs(a-r))}


def summarize(rows):
    """Use pre-attack noise from each reference, never from an engine."""
    if not rows:
        return {}
    ref, old, new = (np.array([r[source]['level'] for r in rows])
                     for source in ('real', 'old', 'new'))
    pre = np.array([r['real']['background'] if r['real']['background'] is not None
                    else [np.inf]*(len(EDGES)-1) for r in rows])
    result = {}
    for i, (lo, hi) in enumerate(zip(EDGES, EDGES[1:])):
        all_notes = np.ones(len(rows), dtype=bool)
        late = ref[:, 3, i] > pre[:, i]+10
        both = late & (ref[:, 1, i] > pre[:, i]+10)
        early = ref[:, 1, i] > pre[:, i]+10

        def entry(mask, win, start=None):
            def value(x):
                y = x[mask, win, i]
                return y if start is None else y-x[mask, start, i]
            return stats(*(value(x) for x in (ref, old, new)))

        result[f'{lo}-{hi}'] = dict(early=entry(all_notes, 1), early_above=entry(early, 1),
                                     late=entry(all_notes, 3), late_above=entry(late, 3),
                                     slope=entry(all_notes, 3, 1), slope_late_above=entry(late, 3, 1),
                                     slope_both_above=entry(both, 3, 1))
    return result


def paired(before, after, use_maps=False):
    filename = 'results.json' if use_maps else 'field.json'
    one, two = (json.loads((d/filename).read_text(encoding='utf8')) for d in (before, after))
    split = one['split']
    if split not in ('dev', 'check') or split != two['split']:
        raise ValueError('Expected a matched development or repeat split')
    if one['options'] != two['options'] or one['version'] != two['version']:
        raise ValueError('Measurement options or format changed')

    if use_maps:
        import maps_study
        import maps_notes
        perfs = {p.id: p for p in maps_study.inventory(['key']) if p.style == 'NO' and p.split == split}
        expected = set(perfs)
        def key(r):
            return r['id']
    else:
        refs = {(n, k, v): path for n, k, v, path, _ in field.entries(split)}
        expected = set(refs)
        def key(r):
            return r['instrument'], r['key'], r['velocity']

    def index(data):
        rows = [r for r in data['rows'] if not use_maps or r['style'] == 'NO']
        idx = {key(r): r for r in rows}
        if not rows or len(rows) != len(idx) or set(idx) != expected:
            raise ValueError('Missing, unexpected or repeated takes')
        return idx

    a, b = index(one), index(two)
    inputs = []
    for entry, r in a.items():
        t = b[entry]
        if use_maps:
            perf = perfs[entry]
            origin, _, k, v = perf.notes[0]
            name = 'MAPS'
            file = entry+'.wav'
            path = maps_notes.ROOT/'key'/file
            if (r['midi'] != t['midi'] or r['midi'] != perf.hashes['mid'] or
                    r['real'] != t['real'] or r['offsets_ms'][0] != t['offsets_ms'][0]):
                raise ValueError('Different reference events')
            ref_hash, onset = r['real'], origin+r['offsets_ms'][0]/1000
            old_on, new_on = (origin+u['offsets_ms'][1]/1000 for u in (r, t))
        else:
            name, k, v = entry
            file = f'{k}-{v}.wav'
            path = refs[entry]
            if r['source'] != t['source'] or r['ref_onset'] != t['ref_onset']:
                raise ValueError('Different reference events')
            ref_hash, onset = r['source'], r['ref_onset']
            old_on, new_on = r['synth_onset'], t['synth_onset']
        meta = dict(instrument=name, key=k, velocity=v, source=ref_hash,
                    old_sha=r['synth'], new_sha=t['synth'], flags=r.get('flags', []),
                    new_flags=t.get('flags', []))
        inputs.append((meta, (path, onset), (before/file, old_on), (after/file, new_on)))
    return dict(split=split, options=one['options'], engines=[one['engine'], two['engine']]), inputs


def analyze(pair):
    meta, real, old, new = pair
    def load(file_onset, digest):
        path, onset = file_onset
        if field.sha(path) != digest:
            raise ValueError(f'Waveform changed: {path}')
        return measure(*field.read(path), onset)
    return dict(**meta, real=load(real, meta['source']), old=load(old, meta['old_sha']),
                new=load(new, meta['new_sha']))


def report(before, after, use_maps=False, workers=3):
    meta, inputs = paired(before, after, use_maps)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(analyze, inputs))
    groups = {}
    for name in sorted({r['instrument'] for r in rows}):
        selected = [r for r in rows if r['instrument'] == name]
        # For the diagnostic subset hold flags fixed to the baseline.
        selections = {'all': selected}
        if use_maps:
            selections['baseline_clear'] = [r for r in selected if not r['flags']]
        for key, subset in selections.items():
            groups[f'{name}/{key}'] = {
                f'{a}-{b}': summarize(_group(subset, (a, b)))
                for a, b in ((21, 47), (48, 77), (78, 108), (21, 108))}
    return dict(version=1, **meta, windows_ms=TIMES, edges_hz=EDGES, normalization_ms=REFERENCE,
                background_ms=BACKGROUND, summary=groups, rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--maps', action='store_true')
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    out = report(args.before, args.after, args.maps, args.workers)
    with args.output.open('x', encoding='utf8') as stream:
        json.dump(out, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')
    for name, regions in out['summary'].items():
        for region, bands in regions.items():
            if not bands:
                continue
            for band in ('2000-4000', '4000-8000'):
                v = bands[band]['slope_both_above']
                print(name, region, band, v['n'], v.get('old_mae'), v.get('new_mae'))


if __name__ == '__main__':
    main()
