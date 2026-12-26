"""Compare two dev field_study runs, retaining stereo cues under channel exchange."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import correlate

import field_compare
import field_study as field

# Exclude the lowest bands (very few cycles in 20 ms) and the top octave
# (extremely sparse). A whole-note gain or swap leaves every value invariant.
BANDS = (field.BANDS[:-1] >= 250) & (field.BANDS[1:] <= 8000)
GATE = 1.e-3
LAG_SECONDS = .19 / 343
WINDOWS = field.WINDOWS[:5]


def spatial(x):
    l, r, c, q = np.moveaxis(x, -1, 0)
    total = np.maximum(l + r, 1.e-30)
    scale = np.maximum(np.sqrt(l*r), 1.e-30)
    return dict(width=field.db(.5-c/total), mono=field.db(.5+c/total),
                balance=abs(field.db(l)-field.db(r)), real=c/scale,
                imag=abs(q/scale), magnitude=np.hypot(c, q)/scale)


def peak(x, rate):
    """Maximum absolute normalized cross-correlation at plausible receiver lags."""
    a, b = x.T
    n = int(LAG_SECONDS * rate)
    energy = np.sqrt(np.sum(a*a)*np.sum(b*b))
    if not energy or len(a) <= n:
        raise ValueError('Missing stereo energy or short frame')
    p = correlate(a, b, method='fft')
    return np.max(abs(p[len(a)-1-n:len(a)+n])) / energy


def extract(rate, raw):
    x, _, _ = field.align(rate, raw)
    windows = [x[round(i*rate/1000):round(j*rate/1000)] for i, j in WINDOWS]
    return np.stack([field.frame(w, rate)[1][BANDS] for w in windows]), peak(windows[0], rate)


def distance(reference, test):
    a, pa = reference
    b, pb = test
    valid = a[..., :2].sum(axis=-1) >= GATE
    out = {'attack_peak': pb-pa}
    ref, model = spatial(a), spatial(b)
    for label, rows in (('attack', slice(0, 1)), ('body', slice(1, 5))):
        use = valid[rows]
        if use.any():
            for key in ref:
                out[label+'_'+key] = np.mean(abs(model[key][rows]-ref[key][rows])[use])
    return out


def load(path, expected):
    if field.sha(path) != expected:
        raise ValueError(f'Changed material: {path}')
    rate, x = field.read(path)
    return extract(rate, x), rate, x[:round(.020*rate)]


def step_change(a, b):
    # Raw, fixed-time PCM, without onset alignment. On the synth side
    # alone, monitor whether the extra arrivals create a sharp step.
    if a[1] != b[1]:
        raise ValueError('Different synthesis rates')
    step = [np.max(abs(np.diff(x, axis=0))) for _, _, x in (a, b)]
    if min(step) <= 0:
        raise ValueError('Silent synthesized onset')
    return 20*np.log10(step[1]/step[0])


def strata(items):
    groups = {}
    for label, keep in (('low', lambda k, v: k < 45), ('mid', lambda k, v: 45 <= k < 76),
                        ('high', lambda k, v: k >= 76), ('pp', lambda k, v: v <= 45),
                        ('mf', lambda k, v: 45 < v < 90), ('ff', lambda k, v: v >= 90)):
        selected = [r for r in items if keep(*r[:2])]
        if selected and len(selected) < len(items):
            groups[label] = field_compare.describe(selected, ('attack_width', 'attack_peak'))
    return groups


def compare(paths):
    reports = [json.loads((p/'field.json').read_bytes()) for p in paths]
    if len(reports) != 2 or any(r['split'] != 'dev' or r['version'] != field.VERSION or
                                r['bands_hz'] != field.BANDS.tolist() or
                                r['windows_ms'] != [list(w) for w in field.WINDOWS] for r in reports):
        raise ValueError('Expected two current development reports')
    field_compare.descriptors(*reports)
    tables = [field_compare.index(r) for r in reports]
    sources = list(field.entries('dev'))
    if set(tables[0]) != {(s, k, v) for s, k, v, *_ in sources}:
        raise ValueError('Wrong development set')
    rows, steps = {}, {}
    for s, k, v, ref_path, expected in sources:
        first, second = (t[s, k, v] for t in tables)
        if expected and first['source'] != expected:
            raise ValueError('Wrong source hash')
        reference = load(ref_path, first['source'])[0]
        pair = [load(p/f'{k}-{v}.wav', r['synth']) for p, r in zip(paths, (first, second))]
        a, b = (distance(reference, item[0]) for item in pair)
        steps.setdefault(s, []).append((step_change(*pair), k, v))
        rows.setdefault(s, []).append((k, v, {m: (a[m], b[m]) for m in a}))
    return dict(engines=[r['engine'] for r in reports], reports=[field.sha(p/'field.json') for p in paths],
                windows_ms=WINDOWS, edges_hz=[250, 500, 1000, 2000, 4000, 8000], gate=GATE,
                lag_seconds=LAG_SECONDS, draws=field_compare.DRAW_COUNT, seed=field_compare.SEED,
                peak_step_db={s: dict(median=float(np.median([x[0] for x in values])),
                                      maximum_key_velocity=list(max(values))) for s, values in steps.items()},
                strata={s: strata(items) for s, items in rows.items()},
                results={s: field_compare.describe(items, sorted(set().union(*(z for k, v, z in items))))
                         for s, items in rows.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', type=Path, nargs=2)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    report = compare(args.folders)
    with args.out.open('x', encoding='utf8') as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write('\n')
