"""Screen for repeatable lines between high partials, not a physical attribution."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch

GRID = np.arange(4000., 7001.)
KEYS = [k for k in range(71, 93) if k % 3 != 1]
STRENGTHS = (56, 78, 100, 111)


def expected(first, b):
    n = np.arange(1, int(10000/first)+1)
    f = first*n*np.sqrt((1+b*n*n)/(1+b))
    f = f[(20 <= f) & (f <= 10000)]
    return np.sort(np.r_[first*n, f, (f + f[:, None]).ravel(), abs(f - f[:, None]).ravel()])


def eligible(frequencies, known):
    j = np.searchsorted(known, frequencies).clip(1, len(known)-1)
    gap = np.minimum(abs(frequencies-known[j-1]), abs(frequencies-known[j]))
    return (gap > np.maximum(45, .01*frequencies)) & (frequencies >= 4000) & (frequencies <= 7000)


def peaks(rate, x, start):
    cut = x[round(start*rate):round((start+.08)*rate)]
    freq, power = field.acoustics.spectrum(cut, rate)
    db = 10*np.log10(power/np.max(power)+1.e-20)
    idx = find_peaks(db, height=-42, prominence=10)[0]
    return freq[idx], db[idx]


def scan(rate, raw, key):
    x, _, _ = field.align(rate, raw)
    f, b, count = field.acoustics.estimate_partials(x, rate, 440*2**((key-69)/12))
    if f is None or b is None or count < 3:
        return None
    known = expected(f, b)
    f1, p1 = peaks(rate, x, .012)
    f2, p2 = peaks(rate, x, .092)
    keep = eligible(f1, known)[:, None] & eligible(f2, known)
    i, j = np.where(keep & (abs(f1[:, None]-f2) <= 20))
    lines = np.column_stack([.5*(f1[i]+f2[j]), p1[i], p2[j]])
    return dict(orders=count, available=round(float(np.mean(eligible(GRID, known))), 5),
                lines=lines.round(4).tolist())


def clusters(points, need):
    # A sliding 40 Hz window with a common centre. One vote per strike.
    groups = []
    for low in sorted(set(x for x, _ in points)):
        upper = [x for x, label in points if low <= x <= low+40]
        names = {label for x, label in points if low <= x <= low+40}
        if len(names) >= need:
            groups.append((.5*(low+max(upper)), len(names)))
    return groups


def summarize(rows, model):
    need = 1 if model.endswith('Plath') else 3
    valid, signals, windows = [], [], []
    for key in KEYS:
        data = [(r['v'], r[model.split('_')[0]]) for r in rows
                if r['key'] == key and r['ref'] == model.split('_')[1] and r[model.split('_')[0]]]
        if len(data) < need:
            continue
        valid.append(key)
        windows.extend(r['available'] for _, r in data)
        points = [(hz, v) for v, r in data for hz, *_ in r['lines']]
        signals.extend((f, key) for f, votes in clusters(points, need))
    common = clusters(signals, 3)
    selected = sorted({k for f, k in signals if not any(abs(f-mid) <= 20 for mid, _ in common)})
    return dict(valid=valid, any_line=sorted({k for f, k in signals}), specific=selected,
                available_p0_p50_p100=np.percentile(windows, [0, 50, 100]).round(5).tolist() if windows else [])


def controls():
    checks = []
    for rate in (48000, 96000):
        # A known stiff string, a separated extra line and a harmonic control.
        for key in (72, 81, 90):
            f = 440*2**((key-69)/12)
            b = .0015
            mask = eligible(GRID, expected(f, b))
            bounds = np.where(np.diff(np.r_[False, mask, False].astype(int)))[0].reshape(-1, 2)
            start, stop = max(bounds, key=lambda a: a[1]-a[0])
            hz = GRID[(start+stop)//2]
            t = np.arange(3*rate)/rate
            phases = [f*n*np.sqrt((1+b*n*n)/(1+b)) for n in range(1, 8)]
            y = sum(np.sin(2*np.pi*g*t)/n for n, g in enumerate(phases, 1))*np.exp(-4*t)
            for more in (False, True):
                x = y + (.05 if more else 0.)*np.sin(2*np.pi*hz*t)*np.exp(-7*t)
                panel = scan(rate, np.stack([x, x*.85], axis=1), key)
                if not panel or (more and not any(abs(fx-hz) <= 20 for fx, *_ in panel['lines'])) or (
                        not more and panel['lines']):
                    raise ValueError(('Sensitivity control', key, more, hz, panel))
                checks.append([rate, key, float(hz), more, len(panel['lines'])])
    demo = [(5100., 51), (5110., 51), (5120., 52), (5139., 53)]
    if not clusters(demo, 3) or clusters(demo[:3], 3):
        raise ValueError('Count distinct conditions')
    return checks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('lib', type=Path)
    p.add_argument('source', type=Path)
    p.add_argument('result', type=Path)
    p.add_argument('--private', type=Path, help='Optional local research diagnostics')
    args = p.parse_args()
    positive = controls()
    sources(args.source)
    engine = Batch(args.lib)
    entries = [e for e in field.entries('dev') if e[0] == 'Plath' and e[1] in KEYS and e[2] == 102]
    entries += [e for e in field.entries('b1') if e[1] in KEYS and e[2] in STRENGTHS]

    def line(e):
        source, k, v, path, _ = e
        rate, raw = field.read(path, seconds=3)
        if np.array_equal(raw[:, 0], raw[:, 1]):
            return None
        digest, j = engine.tone(k, v)
        return dict(key=k, v=v, ref=source, take=field.sha(path), render=digest,
                    recording=scan(rate, raw, k), J=scan(engine.descriptor['rate'], j, k))

    with ThreadPoolExecutor(3) as pool:
        rows = list(filter(None, pool.map(line, entries)))
    raw = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    if args.private:
        with args.private.open('xb') as f:
            f.write(raw)
    names = ('recording_BiVib', 'J_BiVib', 'recording_Plath', 'J_Plath')
    report = dict(dll=field.sha(args.lib), clips=len(rows), skipped=len(entries)-len(rows),
                  fingerprint=sha256(raw).hexdigest(), controls=positive,
                  targets={name: summarize(rows, name) for name in names})
    with args.result.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    print(len(rows), len(entries)-len(rows))
    for name in names:
        print(name, report['targets'][name])


if __name__ == '__main__':
    main()
