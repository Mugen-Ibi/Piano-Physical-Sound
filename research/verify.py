"""Compare original WAV reports with a memory run, including every audio hash."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .framework import provenance


def audio_hashes(report):
    """Render order is part of the identity, including both sides of each pedal pair."""
    if 'reports' in report:
        outputs = [record['sha256'] for group in report['reports'].values()
                   for row in group['rows'] for record in row['model']]
    else:
        outputs = [row['synth'] for row in report['rows']]
    if not outputs or any(not isinstance(h, str) or len(h) != 64 or
                          not set(h) <= set("0123456789abcdef") for h in outputs):
        raise ValueError('Invalid or missing WAV hashes')
    return outputs


def compare(reference, candidate):
    files = [Path(p) for p in (reference, candidate)]
    before, after = [json.loads(f.read_bytes()) for f in files]
    engines = [d.pop('engine') for d in (before, after)]
    routes = [d.pop('render', None) for d in (before, after)]
    if not all(len(x) == 64 for x in engines):
        raise ValueError('Missing engine fingerprint')
    if before != after:
        fields = sorted(k for k in before.keys() | after.keys()
                        if k not in before or k not in after or before[k] != after[k])
        raise ValueError(f'Comparison failed in {fields}')
    outputs = audio_hashes(before)
    return dict(version=before['version'], split=before['split'], outputs=len(outputs),
                distinct_outputs=len(set(outputs)), engines=engines, routes=routes,
                input_reports=[provenance.digest(p) for p in files],
                wav_hash_list_sha256=sha256(''.join(outputs).encode('ascii')).hexdigest(),
                payload='Every field except top-level engine and render matched')


def old_ensemble(reference, candidate, label='candidate'):
    """Verify one side of the historical two-executable PCD comparison."""
    old, new = (json.loads(Path(p).read_bytes()) for p in (reference, candidate))
    split = {'dev': 'dev', 'holdout': 'check'}[old['split']]
    fields = ('seconds', 'analysis_rate', 'window', 'hop', 'band_edges_hz', 'band_floor_db', 'gate_db')
    if new['version'] != 1 or new['split'] != split or any(old[k] != new[k] for k in fields):
        raise ValueError('Different ensemble design')
    ids = []
    for before, after in zip(old['details'], new['rows'], strict=True):
        selected = before[label]
        row = {k: v for k, v in before.items() if k not in ('baseline', 'candidate')}
        row.update(synth=selected.pop('wav_sha256'), candidate=selected)
        if row != after or len(row['synth']) != 64 or row['id'] in ids:
            raise ValueError(f"Different or duplicate ensemble record {row['id']}")
        ids.append(row['id'])
    if not ids:
        raise ValueError('Empty ensemble report')
    return dict(split=split, side=label, ids=ids, notes=sum(r['notes'] for r in new['rows']),
                old_engine=old['engines'][label]['sha256'], new_engine=new['engine'],
                reports=[provenance.digest(p) for p in (reference, candidate)],
                payload='All reference, annotation, gate, WAV and metric records matched')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reference', type=Path)
    p.add_argument('candidate', type=Path)
    p.add_argument('--out', type=Path)
    p.add_argument('--old-ensemble', choices=['baseline', 'candidate'])
    args = p.parse_args()
    result = (old_ensemble(args.reference, args.candidate, args.old_ensemble) if args.old_ensemble
              else compare(args.reference, args.candidate))
    if args.out:
        provenance.write_new(args.out, result)
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
