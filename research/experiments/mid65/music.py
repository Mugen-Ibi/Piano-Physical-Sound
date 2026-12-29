"""Summarize V07 MAPS replays and unprocessed repertoire renders."""
import json
from pathlib import Path

import numpy as np
from research.experiments.voicing07.collect import field


def music(song):
    signals = [field.read(Path(f'artifacts/{tag}/{song}.wav'), seconds=90) for tag in 'JM']
    assert signals[0][0] == signals[1][0] == 48000
    j, m = (s[1] for s in signals)
    assert j.shape == m.shape and np.isfinite(j).all() and np.isfinite(m).all()
    def level(x):
        return field.db(np.mean(x**2))
    def blocks(x):
        return field.db(np.mean(x[:len(x)//9600*9600].reshape(-1, 9600, 2)**2, axis=(1, 2)))
    a, b = blocks(j), blocks(m)
    active = a > max(a)-35
    i = int(np.argmin(np.where(active, b-a, np.inf)))
    return dict(frames=len(j), peak=[float(abs(x).max()) for x in [j, m]],
                rms_delta_db=level(m)-level(j), diff_vs_j_db=level(m-j)-level(j),
                largest_fall_db=b[i]-a[i], start_ms=200*i,
                sha=[field.sha(Path(f'artifacts/{tag}/{song}.wav')) for tag in 'JM'])


def summary():
    records = [json.loads(Path(f'artifacts/{tag}/formal/maps/results.json').read_text('utf8'))['rows']
               for tag in 'JM']
    assert len(records[0]) == len(records[1]) == 402
    for a, b in zip(*records, strict=True):
        assert a['id'] == b['id']
    data = {}
    for name, predicate in [('all', lambda r: True), ('chord', lambda r: r['style'].startswith('P')),
                            ('repeats', lambda r: r['style'] == 'RE')]:
        pairs = [(j, m) for j, m in zip(*records, strict=True) if predicate(j)]
        row = dict(n=len(pairs), changed=sum(j['synth'] != m['synth'] for j, m in pairs))
        for metric in ('attack', 'spectrum_mae', 'envelope_mae', 'rise_mae', 'off_150'):
            x = [[r['delta'][metric] for r in pair] for pair in pairs
                 if all(metric in r['delta'] for r in pair)]
            if x:
                row[metric] = np.mean(np.abs(x), axis=0).round(5).tolist()
        data[name] = row
    return data


if __name__ == '__main__':
    print(json.dumps(dict(maps=summary(), songs={s: music(s) for s in ('touch', 'echo', 'prism')}),
                     indent=2, allow_nan=False))
