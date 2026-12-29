"""Cross-check locked BiVib runs against their ordered extraction index.

Use after research/tools/bivib.py verification and the two acoustic runs. Does not
authorize, fetch or open additional recordings. See docs/rd07/freeze-1.md.
"""
from pathlib import Path
from hashlib import sha256
import argparse
import json
import re

import numpy as np

import field_compare as fc

THRESHOLDS = dict(mean_erb_mae=.15, late=.50, end=.50, dynamic_span=.50)
NAMES = {'b1': 'BiVib', 'b2': 'BiVib upright'}
KEYS = tuple(range(21, 109))
VELOCITIES = tuple(range(12, 112, 11))


def ordered(checksums):
    if not checksums or not all(re.fullmatch('[a-f0-9]{64}', v) for v in checksums):
        raise ValueError('Missing or invalid file digest')
    return sha256(''.join(checksums).encode('ascii')).hexdigest()


def archive_index(path):
    rows, blocks = [], []
    for p in sorted(path.glob('block-*.json'), key=lambda q: int(q.stem.split('-')[1])):
        info = json.loads(p.read_bytes())
        if p.name != f"block-{info['block']}.json" or not info['files']:
            raise ValueError('Unexpected archive block')
        blocks.append(dict(block=info['block'], packed_sha256=info['packed_sha256'], n=len(info['files'])))
        rows.extend(info['files'])
    if sorted((v['key'], v['velocity']) for v in rows) != [(k, v) for k in KEYS for v in VELOCITIES]:
        raise ValueError('Expected the complete 88 x 10 cohort')
    return rows, blocks


def check_units(report, rows, folder=None):
    name = NAMES[report['split']]
    units = fc.index(report)
    files = []
    for row in rows:
        k, v = row['key'], row['velocity']
        rec = units.get((name, k, v))
        if not rec or row['sha256'] != rec['source']:
            raise ValueError(f'Recording mismatch: {k}-{v}')
        if folder and sha256((folder/f'{k}-{v}.wav').read_bytes()).hexdigest() != rec['synth']:
            raise ValueError(f'Modified render: {k}-{v}')
        files.append(rec['synth'])
    if len(units) != len(rows):
        raise ValueError('Other units in report')
    return ordered(files)


def alarms(groups):
    results = {}
    for label, stats in groups.items():
        if not THRESHOLDS.keys() <= stats.keys():
            raise ValueError(f'Incomplete comparison at {label}')
        results[label] = [k for k, limit in THRESHOLDS.items() if stats[k]['change'] > limit]
    return results


def trajectory(reports):
    """Within-key level changes relative to the same reference velocity."""
    index = [fc.index(o) for o in reports]
    inst = NAMES[reports[0]['split']]
    data = {}
    for group, keys in (('all', KEYS), ('low', KEYS[:24]), ('mid', KEYS[24:55]), ('high', KEYS[55:])):
        def coords(v):
            a, b = [[t[inst, k, v] for k in keys] for t in index]
            real = np.array([r['ref_dbfs'] for r in a])
            levels = np.array([real]+[real + np.array([r['delta']['level'] for r in x]) for x in (a, b)])
            return a, b, levels
        base = coords(78)[2]
        out = []
        for v in VELOCITIES:
            a, b, levels = coords(v)
            out.append(dict(velocity=v, relative_to_78_db=np.mean(levels-base, axis=1).round(5).tolist(),
                            errors={m: np.mean([[r['delta'][m] for r in x] for x in (a, b)], axis=1).round(5).tolist()
                                    for m in ('attack', 'body_high', 'mean_erb_mae', 'late', 'end')}))
        data[group] = out
    return data


def audit(a, b, cache, change):
    raw = [(folder/'field.json').read_bytes() for folder in (a, b)]
    reports = [json.loads(r) for r in raw]
    comparison = fc.build(*reports)
    comparison['reports'] = [sha256(r).hexdigest() for r in raw]
    if change and json.loads(change.read_bytes()) != comparison:
        raise ValueError('Paired estimates differ from the first measurement')
    split = comparison['split']
    rows, blocks = archive_index(cache)
    result = dict(version=1, source_order='archive', source_digest=ordered([r['sha256'] for r in rows]),
                  blocks=blocks, comparison=comparison, limits=THRESHOLDS,
                  alerts=alarms(comparison['results'][NAMES[split]]),
                  render_digests=[check_units(rep, rows, f) for rep, f in zip(reports, (a, b), strict=True)],
                  trajectory=trajectory(reports))
    items = reports[0]['rows']
    result['n_with_background'] = sum(r['background_dbfs'] is not None for r in items)
    result['origin_percentiles_ms'] = np.percentile([r['ref_onset']*1000 for r in items],
                                                     [0, 5, 50, 95, 100]).round(5).tolist()
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('cache', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--compare', type=Path, help='Require the same statistics as a saved field_compare result')
    args = parser.parse_args()
    result = audit(args.before, args.after, args.cache, args.compare)
    with args.out.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=1, allow_nan=False)
        stream.write('\n')
    print(result['source_digest'], result['alerts'])
