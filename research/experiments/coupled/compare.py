"""R38a. Check repeatability and report platform differences, keeping paired grid and gates."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from . import analyze, trial


def read(folder):
    r = json.loads((folder / 'result.json').read_bytes())
    if (r['native'] != trial.verified(folder) or r['script'] != ledger.digest(analyze.__file__)
            or r['trials'] != 27456):
        raise ValueError('Different protocol or raw measurements')
    return r


def differences(a, b, label):
    def load(folder):
        path, wave = trial.output_files(folder, label)
        with path.open(encoding='ascii', newline='') as source:
            data = list(csv.DictReader(source))
        if [tuple(float(r[k]) for k in analyze.IDENTITY) for r in data] != list(trial.grid()):
            raise ValueError('Not the same trial grid')
        return {k: np.array([float(r[k]) for r in data]) for k in data[0]}, np.fromfile(wave, dtype='<f8')

    x, p = load(a)
    y, q = load(b)
    if not np.array_equal(x['frames'], y['frames']) or x['frames'].sum() != len(p) or len(q) != len(p):
        raise ValueError('Unpaired force traces')
    starts = np.r_[0, x['frames'].astype(int).cumsum()[:-1]]
    errors = np.abs(p - q)
    fraction = np.add.reduceat(errors, starts) / np.add.reduceat(p, starts)
    fields = ['speed', 'K', 'partials', 'impulse', 'force', 'bounce', 'wire', 'total', 'contacts', 'max_cs']
    mask1 = np.stack([x[k] > t for k, t in analyze.GATES.items()])
    mask2 = np.stack([y[k] > t for k, t in analyze.GATES.items()])
    return dict(raw_max_N=float(errors.max()), l1=analyze.stats(fraction),
                peak_case=list(trial.grid())[int(np.argmax(fraction))],
                failure_changes=int((mask1.any(0) != mask2.any(0)).sum()),
                gate_changes={name: int(diff.sum()) for name, diff in zip(analyze.GATES, mask1 != mask2)},
                absolute={name: analyze.stats(np.abs(x[name] - y[name])) for name in fields})


def compare(base, repeat, other):
    x, y, z = map(read, (base, repeat, other))
    if not (x['outcomes'] == y['outcomes'] and x['controls'] == y['controls'] and all(
            a['sha256'] == b['sha256'] for a, b in zip(x['native']['finish']['runs'],
                                                       y['native']['finish']['runs'], strict=True))):
        raise ValueError('Same-platform replication failed')
    delta = {name: differences(base, other, name) for name in trial.LABELS}
    return dict(id='R38a-repeat', same_platform_sample_match=True, base=ledger.digest(base / 'result.json'),
                replica=y['native'], other=z['native'], result=ledger.digest(other / 'result.json'),
                script=ledger.digest(__file__), differences=delta)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for f in ('base', 'repeat', 'other', 'dest'):
        p.add_argument(f, type=Path)
    a = p.parse_args()
    d = compare(a.base, a.repeat, a.other)
    ledger.write_new(a.dest, d)
    for k, v in d['differences'].items():
        print(k, v['failure_changes'], v['raw_max_N'], v['l1']['max'], v['absolute']['bounce']['max'])
