"""Pair MAPS measurements by exact recording. Resample whole pitch sets.

All trials from one pitch or one combination of pitches move together.
A different chord sharing a pitch is a different cluster. The intervals
describe this corpus and do not model all possible dependence.
"""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

import field_compare as fc
import maps_study as study

REFERENCE = ('style', 'keys', 'velocities', 'pedal', 'midi', 'real', 'noise',
             'active_frames', 'reference_release')


def index(report):
    rows = report['rows']
    entries = {r['id']: r for r in rows}
    if len(entries) != len(rows) or not entries:
        raise ValueError('empty or duplicate event')
    for name, r in entries.items():
        if (not name or not r['keys'] or not r['synth'] or not r['real'] or not r['midi']
                or study.partition(r['keys']) != report['split']
                or len(r['velocities']) != len(r['keys']) or not r['delta']
                or not np.isfinite(list(r['delta'].values())).all()):
            raise ValueError(f'invalid event {name}')
    return entries


def compare(first, second, draws=fc.DRAW_COUNT):
    # Initial reports predate the optional single-style filter.
    if (first['split'] not in ('dev', 'check') or first['version'] != 1 or draws < 0 or
            first.get('style') != second.get('style') or
            any(first[k] != second[k] for k in ('split', 'version', 'groups'))):
        raise ValueError('incompatible splits or design')
    old, new = index(first), index(second)
    if old.keys() != new.keys():
        raise ValueError('unpaired recordings')
    clusters = sorted({tuple(sorted(set(r['keys']))) for r in old.values()})
    labels = {keys: i for i, keys in enumerate(clusters)}
    data = defaultdict(list)
    trace = sha256()
    for name in sorted(old):
        a, b = old[name], new[name]
        if (any(a[k] != b[k] for k in REFERENCE) or a['delta'].keys() != b['delta'].keys()
                or any(a[k][0] != b[k][0] for k in ('offsets_ms', 'early_dbfs'))):
            raise ValueError(f'changed reference or mask {name}')
        trace.update(json.dumps([name, a['midi'], a['real'], a['synth'], b['synth']],
                                separators=(',', ':')).encode())
        key = labels[tuple(sorted(set(a['keys'])))]
        values = {k: (v, b['delta'][k]) for k, v in a['delta'].items()}
        style = 'chord' if a['style'].startswith('P') else a['style']
        for label in (style, style+('-down' if a['pedal'] else '-up')):
            data[label].append((key, bool(a['flags'] or b['flags']), values))

    def aggregate(rows):
        keys = sorted({metric for _, _, values in rows for metric in values})
        return fc.describe(rows, keys, draws)
    report = {name: dict(n=len(group), flagged=sum(int(row[1]) for row in group),
                         all=aggregate(group), unflagged=aggregate([r for r in group if not r[1]]))
              for name, group in sorted(data.items())}
    return dict(version=1, split=first['split'], n=len(old), cluster='sorted unique keys',
                draws=draws, seed=fc.SEED, trace=trace.hexdigest(),
                engines=[r['engine'] for r in (first, second)],
                options=[r['options'] for r in (first, second)], results=report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    inputs = [(folder/'results.json').read_bytes() for folder in (args.before, args.after)]
    data = compare(*(json.loads(s) for s in inputs))
    data['reports'] = [sha256(s).hexdigest() for s in inputs]
    with args.output.open('x', encoding='utf8') as fp:
        json.dump(data, fp, indent=1, allow_nan=False)
        fp.write('\n')
    print(data['split'], data['n'], data['trace'])
    for name, x in data['results'].items():
        if '-' in name:
            continue
        print(name, x['n'], x['flagged'],
              ' '.join(f"{k}={v['change']:+.3f}" for k, v in x['all'].items() if k in
                       ('envelope_mae', 'spectrum_mae', 'off_320', 'rise_mae', 'side_mae', 'air_mae')))


if __name__ == '__main__':
    main()
