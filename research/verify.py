"""Compare original WAV reports with a memory run, including every audio hash."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from .framework import provenance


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
    if 'reports' in before:
        outputs = [record['sha256'] for group in before['reports'].values()
                   for row in group['rows'] for record in row['model']]
    else:
        outputs = [row['synth'] for row in before['rows']]
    if not outputs or any(len(h) != 64 for h in outputs):
        raise ValueError('Missing WAV hashes')
    return dict(version=before['version'], split=before['split'], outputs=len(outputs),
                distinct_outputs=len(set(outputs)), engines=engines, routes=routes,
                input_reports=[provenance.digest(p) for p in files],
                wav_hash_list_sha256=sha256(''.join(outputs).encode('ascii')).hexdigest(),
                payload='Every field except top-level engine and render matched')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('reference', type=Path)
    p.add_argument('candidate', type=Path)
    p.add_argument('--out', type=Path)
    args = p.parse_args()
    result = compare(args.reference, args.candidate)
    if args.out:
        provenance.write_new(args.out, result)
    print(json.dumps(result, indent=1))


if __name__ == '__main__':
    main()
