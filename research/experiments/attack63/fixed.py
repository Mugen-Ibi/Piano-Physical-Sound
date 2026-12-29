"""Fixed musical clock, both isolated and in the original Steps performance."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
from research.experiments.voicing07.collect import ROOT
from .diagnose import field, Batch, frame


def measure(x, k):
    power = [frame(x, 48000, k, a, b) for a, b in [(0, 8), (3, 48), (40, 120)]]
    first, a, s = field.db(power)
    return np.r_[first[0], a[:2], a[1]-a[0], s[:2], a[1]-s[0]]


def music(folder):
    rows = subprocess.check_output([folder/'atelier.exe', 'notes', ROOT/'examples/steps.piano'])
    events = list(map(json.loads, rows.splitlines()))
    fs, x = field.read(folder/'steps.wav', seconds=60)
    if fs != 48000:
        raise ValueError('unexpected rate')
    data = []
    for _, t, k, v in events:
        if k >= 74 and not any(time == t and key > k for _, time, key, _ in events):
            data.append([t, k, v, *measure(x[round(t*fs):], k)])
    return events, np.array(data)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('before', type=Path)
    p.add_argument('candidate', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    out = dict(names='first attack air share body bodyAir relativeAir'.split(), steps={}, fixed={})
    folders = [args.before, args.candidate]
    a, old = music(args.before)
    b, new = music(args.candidate)
    if a != b:
        raise ValueError('performance mismatch')
    delta = new[:, 3:]-old[:, 3:]
    out['steps'] = dict(wav=[field.sha(d/'steps.wav') for d in folders],
                        columns=['seconds', 'key', 'velocity', *out['names']],
                        delta=np.c_[old[:, :3], delta].round(5).tolist())
    models = [Batch(d/'v.dll').instance() for d in folders]
    for v in [34, 78, 102, 116]:
        for a, b in [(76, 80), (81, 90), (91, 99), (100, 108)]:
            levels = np.array([[measure(m.tone(k, v, .25).astype(float), k)
                                for k in range(a, b+1)] for m in models])
            out['fixed'][f'{a}-{b}-{v}'] = levels.mean(axis=1).round(5).tolist()
    args.output.write_text(json.dumps(out, separators=(',', ':'))+'\n', encoding='utf8')
    print('all, descent', delta.mean(0), delta[(old[:, 0]>=7.3) & (old[:, 0]<11)].mean(0))
    print(np.c_[old[:, :3], delta][old[:, 1]>=92].round(3))
    for name, value in out['fixed'].items():
        if name.endswith('102'):
            print(name, np.diff(value, axis=0).round(4))


if __name__ == '__main__':
    main()
