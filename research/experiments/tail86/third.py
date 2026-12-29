"""Trichords. Predict later stereo windows and transfer across two velocities."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .poles import Batch, TIMES, coefficients, errors, field, infer, sources, summary


def fit(z, start):
    result = errors(z, start)
    y = z[start:start+57]
    test = z[start+67:start+87]
    params = infer(y, 3)
    if params is None or not result:
        return None
    p, a = params
    predicted = p ** np.arange(67, 87)[:, None] @ a
    result['err3'] = float(np.sum(abs(predicted-test)**2) / np.sum(abs(test)**2))
    hz = np.angle(p) / (.02 * np.pi)
    gap = float(hz[-1]-hz[0])
    loss = -100 * np.log(abs(p))
    amp = np.linalg.norm(a, axis=1) * abs(p)**28
    ratio = float(amp.min()/amp.max())
    triple = (np.all(abs(hz) <= 15) and np.all((loss >= -.25) & (loss <= 15)) and
              ratio >= .1 and np.min(np.diff(hz)) >= .5 and gap <= 12)
    result.pop('pair')
    result.update(hz=hz.tolist(), loss=loss.tolist(), gap=gap, balance=ratio, triple=bool(triple))
    return result


def classify(z):
    tests = [fit(z, start) for start in (0, 18)]
    stable = all(t and t['triple'] for t in tests) and max(abs(np.subtract(*[t['hz'] for t in tests]))) <= .65
    success = stable and all(t['err3'] <= .5 * min(1., t['err1'], t['err2']) for t in tests)
    return dict(stable=bool(stable), predicts=bool(success), fits=tests)


def transfer(a, b):
    train = TIMES <= 900
    check = TIMES >= 1010
    scale = np.vdot(a[train], b[train]) / np.vdot(a[train], a[train])
    return float(np.sum(abs(a[check]*scale-b[check])**2) / np.sum(abs(b[check])**2))


def inspect(panel, lookup, engine):
    rows, pairs = [], []
    before = {}
    for item in panel:
        name, key, v = item['source'], item['key'], item['v']
        if not 75 <= key <= 88 or v < 91:
            continue
        path = lookup[name, key, v][3]
        raw = field.read(path)
        digest, y = engine.tone(key, v)
        if [field.sha(path), digest] != item['hashes'][:2]:
            raise ValueError('Changed source or control')
        p = item['panel'][0]
        active = np.all(np.array(p['keep'])[:, :, 0], axis=0)
        signals = [raw, (engine.descriptor['rate'], y)]
        peaks = np.array(p['hz'])
        traces = [coefficients(rate, data, hz) for (rate, data), hz in zip(signals, peaks)]
        for i in np.flatnonzero(active):
            rows.append(dict(name=name, key=key, v=v, h=int(i+1),
                             recorded=classify(traces[0][:, i]), J=classify(traces[1][:, i])))
        if name != 'BiVib':
            continue
        if v == 100:
            before[key] = (peaks, active, traces, raw[1])
        else:
            assert v == 111
            old_peaks, valid, first, old_raw = before[key]
            if np.array_equal(old_raw, raw[1]):
                raise ValueError('Same take across two velocities')
            aligned = [coefficients(rate, data, hz) for (rate, data), hz in zip(signals, old_peaks)]
            for i in np.flatnonzero(valid & active):
                ratios = [[transfer(a[:, i], b[:, i]), transfer(b[:, i], a[:, i])]
                          for a, b in zip(first, aligned)]
                pairs.append(dict(key=key, h=int(i+1), recorded=ratios[0], J=ratios[1]))
    return rows, pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('sources', type=Path)
    parser.add_argument('details', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fits', type=Path)
    args = parser.parse_args()
    sources(args.sources)
    control = Path(__file__).resolve().parents[2] / 'measurements' / 'tail86' / 'summary.json'
    raw = args.details.read_bytes()
    if sha256(raw).hexdigest() != json.loads(control.read_bytes())['sha']:
        raise ValueError('Use the measured R86 panel')
    lookup = {e[:3]: e for split in ('dev', 'b1') for e in field.entries(split)}
    rows, pairs = inspect(json.loads(raw), lookup, Batch(args.library))
    data = json.dumps([rows, pairs], allow_nan=False, separators=(',', ':')).encode()
    if args.fits:
        with args.fits.open('xb') as f:
            f.write(data)
    groups = list(summary(rows, 3))
    strengths = []
    for upper in (True, False):
        for label in ('recorded', 'J'):
            x = np.array([r[label] for r in pairs if (r['h'] > 1) == upper])
            strengths.append(dict(upper=upper, label=label, n=len(x), ok=int(np.sum(x.max(axis=1) <= .5)),
                                  median=np.median(x, axis=0).round(6).tolist()))
    result = dict(sha=sha256(data).hexdigest(), n=len(rows), cross=strengths, groups=groups)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    print(result['n'], result['sha'])


if __name__ == '__main__':
    main()
