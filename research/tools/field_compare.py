
"""Compare paired runs of field_study. Descriptive intervals, not equivalence tests.

An instrument is never pooled with another; all observations of a key move
together in the bootstrap. Audio is unnecessary once both raw reports exist.
"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np

DRAW_COUNT = 4096
SEED = 870264
TRACK = ('attack', 'early', 'fall', 'late', 'tail', 'end', 'end_snr10', 'beat', 'balance_motion',
         'mono_motion', 'body_centroid_oct', 'body_high', 'body_erb_mae', 'mean_erb_mae', 'band_mae',
         'width_mae', 'balance_mae', 'coherence_mae', 'quadrature_mae', 'body_mono',
         'dynamic_span', 'high_span')
# The reference selector must not change with the candidate.
REFERENCE = ('source', 'ref_onset', 'ref_dbfs', 'ref_db', 'background_dbfs')


def index(report):
    rows = report['rows']
    table = {(r['instrument'], r['key'], r['velocity']): r for r in rows}
    if not rows or len(table) != len(rows) or len(rows) != report['count']:
        raise ValueError('Empty, duplicate or missing report rows')
    for (name, k, v), row in table.items():
        if (not name or not 21 <= k <= 108 or not 1 <= v <= 127 or not row['source']
                or not row['synth'] or not all(np.isfinite(list(row['delta'].values())))):
            raise ValueError('Invalid measurements')
    return table


def descriptors(first, second):
    for flag in ('version', 'split', 'windows_ms', 'bands_hz'):
        if first[flag] != second[flag]:
            raise ValueError(f'Incompatible settings: {flag}')
    a, b = index(first), index(second)
    if set(a) != set(b):
        raise ValueError('Unpaired source sets')
    result = defaultdict(list)
    for unit in sorted(a):
        before, after = a[unit], b[unit]
        if (any(before[k] != after[k] for k in REFERENCE)
                or set(before['delta']) != set(after['delta'])):
            raise ValueError(f'Inconsistent references or masks: {unit}')
        name, k, v = unit
        values = {metric: (value, after['delta'][metric]) for metric, value in before['delta'].items()}
        result[name].append((k, v, values))
    return result


def spans(rows):
    # Dynamic level differences within a single key cancel fixed mic gains.
    by_key = defaultdict(list)
    for k, v, data in rows:
        by_key[k].append((v, data))
    out = []
    for k, group in by_key.items():
        if len(group) < 2:
            continue
        low, high = min(group)[1], max(group)[1]
        out.append((k, None, {stat: np.subtract(high[metric], low[metric]) for metric, stat in
                             [('level', 'dynamic_span'), ('body_high', 'high_span')]}))
    return out


def describe(rows, metrics=TRACK, draws=DRAW_COUNT):
    # Observation-weighted paired MAE. Report both directions of error.
    # Independent key draws within an instrument; all dynamics of a key
    # stay together. Only use keys with at least one eligible observation.
    out = {}
    weights = {}
    for key in metrics:
        cells = [(k, z[key]) for k, _, z in rows if key in z]
        if not cells:
            continue
        nums, pairs = zip(*cells)
        values = np.asarray(pairs)
        unsigned = np.abs(values)
        difference = unsigned[:, 1] - unsigned[:, 0]
        keys, groups, count = np.unique(nums, return_inverse=True, return_counts=True)
        n = len(keys)
        ci = None
        if n >= 2 and draws > 0:
            if n not in weights:
                rng = np.random.default_rng(SEED)
                weights[n] = rng.multinomial(n, np.full(n, 1./n), size=draws).astype(float)
            w = weights[n]
            mean = (w @ np.bincount(groups, difference)) / (w @ count)
            ci = np.quantile(mean, [.025, .975]).round(6).tolist()
        out[key] = dict(n=len(values), keys=n, mae=unsigned.mean(axis=0).round(6).tolist(),
                        mean=values.mean(axis=0).round(6).tolist(),
                        change=round(float(difference.mean()), 6), ci95=ci,
                        improved=int((difference < 0).sum()), worsened=int((difference > 0).sum()))
    return out


def build(first, second, draws=DRAW_COUNT, strata=True):
    subsets = descriptors(first, second)
    results = {}
    for instrument, rows in subsets.items():
        groups = dict(all=describe(rows + spans(rows), draws=draws))
        if strata:
            for label, predicate in (('low', lambda k, v: k < 45), ('mid', lambda k, v: 45 <= k < 76),
                                     ('high', lambda k, v: k >= 76), ('pp', lambda k, v: v <= 45),
                                     ('mf', lambda k, v: 45 < v < 90), ('ff', lambda k, v: v >= 90)):
                subset = [r for r in rows if predicate(*r[:2])]
                if subset and len(subset) < len(rows):
                    groups[label] = describe(subset + spans(subset), draws=draws)
        results[instrument] = groups
    return dict(version=1, split=first['split'], draws=draws, seed=SEED,
                engine=[first['engine'], second['engine']], options=[first['options'], second['options']],
                results=results)


def run(paths, output=None, strata=True):
    raw = [(p/'field.json' if p.is_dir() else p).read_bytes() for p in paths]
    result = build(*(json.loads(data) for data in raw), strata=strata)
    result['reports'] = [hashlib.sha256(data).hexdigest() for data in raw]
    for name, report in result['results'].items():
        print(name)
        for metric, row in report['all'].items():
            before, after = row['mae']
            ci = row['ci95']
            band = 'n/a' if ci is None else f'[{ci[0]:+8.4f}, {ci[1]:+8.4f}]'
            print(f"{metric:>20} {row['n']:4d} {before:7.3f} -> {after:7.3f} {row['change']:+8.4f} {band}")
    if output:
        with output.open('x', encoding='utf8') as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write('\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('reports', type=Path, nargs=2)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--brief', action='store_true', help='Omit exploratory strata')
    args = parser.parse_args()
    run(args.reports, args.out, not args.brief)
