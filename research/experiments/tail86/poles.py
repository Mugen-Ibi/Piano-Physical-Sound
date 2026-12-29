"""Predict held treble partials as shared stereo poles, with time separation."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .measure import Batch, field, sources

TIMES = np.arange(340, 1381, 10)


def coefficients(rate, y, peaks):
    # Centre of the Hann window is the phase reference. Include the
    # real start time so a 10 ms step need not be exactly integral.
    x = field.align(rate, y)[0]
    n = round(.1 * rate)
    w = np.hanning(n)
    starts = np.rint((TIMES - 50) * rate / 1000).astype(int)
    k = np.exp(-2j * np.pi * np.outer(peaks, np.arange(n) / rate)) * w / w.sum()
    z = np.stack([k @ x[t:t+n] for t in starts])
    return z * np.exp(-2j * np.pi * np.outer(starts / rate, peaks))[:, :, None]


def infer(z, n):
    # Use the column space of the joint Hankel matrix. Both channels
    # share the two complex frequencies, with independent residues.
    h = np.hstack([np.lib.stride_tricks.sliding_window_view(c, 28).T for c in z.T])
    u = np.linalg.svd(h, full_matrices=False)[0][:, :n]
    poles = np.linalg.eigvals(np.linalg.lstsq(u[:-1], u[1:], rcond=None)[0])
    poles = poles[np.argsort(np.angle(poles))]
    if np.min(abs(poles)) < .1 or np.max(abs(poles)) > 2:
        return None
    v = poles ** np.arange(len(z))[:, None]
    a = np.linalg.lstsq(v, z, rcond=None)[0]
    return poles, a


def errors(z, start):
    y = z[start:start+57]
    test = z[start+67:start+87]
    assert len(test) == 20
    result = {}
    for rank in (1, 2):
        params = infer(y, rank)
        if params is None:
            return None
        p, a = params
        indices = np.arange(67, 87)
        predicted = p ** indices[:, None] @ a
        energy = np.sum(abs(test)**2)
        if not energy:
            return None
        result[f'err{rank}'] = float(np.sum(abs(predicted-test)**2) / energy)
    amp = np.linalg.norm(a, axis=1) * abs(p)**28
    hz = np.angle(p) / (.02 * np.pi)
    loss = -100 * np.log(abs(p))
    ratio = float(amp.min() / amp.max())
    gap = float(hz[1] - hz[0])
    good = (np.all(abs(hz) <= 15) and np.all((loss >= -.25) & (loss <= 15)) and
            ratio >= .1 and .5 <= gap <= 12)
    result.update(hz=hz.tolist(), loss=loss.tolist(), gap=gap, balance=ratio, pair=bool(good))
    return result


def classify(z):
    tests = [errors(z, start) for start in (0, 18)]
    stable = all(t and t['pair'] for t in tests) and max(abs(np.subtract(*[t['hz'] for t in tests]))) <= .65
    success = stable and all(t['err2'] <= min(.5, .5*t['err1']) for t in tests)
    return dict(stable=bool(stable), predicts=bool(success), fits=tests)


def observe(item, entry, engine):
    name, key, v, path, _ = entry
    rate, raw = field.read(path)
    digest, y = engine.tone(key, v)
    if [field.sha(path), digest] != item['hashes'][:2]:
        raise ValueError('Changed source or control')
    p = item['panel'][0]
    assert p['late'] and p['width'] == 100
    active = np.all(np.array(p['keep'])[:, :, 0], axis=0)
    first = coefficients(rate, raw, np.array(p['hz'][0]))
    second = coefficients(engine.descriptor['rate'], y, np.array(p['hz'][1]))
    for i in np.flatnonzero(active):
        yield dict(name=name, key=key, v=v, h=int(i+1),
                   recorded=classify(first[:, i]), J=classify(second[:, i]))


def summary(rows, rank=2):
    for name in sorted({r['name'] for r in rows}):
        for velocity in (None, 100, 111) if name == 'BiVib' else (None,):
            for upper in (True, False):
                part = [r for r in rows if r['name'] == name and (r['h'] > 1) == upper
                        and (velocity is None or r['v'] == velocity)]
                keys = sorted({r['key'] for r in part})
                if not keys:
                    continue
                valid = {label: [r for r in part if r[label]['predicts']] for label in ('recorded', 'J')}
                details = {}
                for label, take in valid.items():
                    fits = [fit for r in take for fit in r[label]['fits']]
                    details[label] = dict(stable=sum(r[label]['stable'] for r in part),
                                          n=len(take), keys=sorted({r['key'] for r in take}))
                    if fits:
                        details[label]['quartiles'] = {k: np.percentile([p[k] for p in fits], [25,50,75])
                                                        .round(5).tolist() for k in
                                                        ['gap', 'balance'] + [f'err{i+1}' for i in range(rank)]}
                hit = {r['key'] for r in part if r['recorded']['predicts'] and not r['J']['predicts']}
                yield dict(source=name, v=velocity, upper=upper, n=len(part), keys=keys,
                           record_only=sorted(hit), **details)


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
    engine = Batch(args.library)
    rows = [r for item in json.loads(raw) if 75 <= item['key'] <= 88 and item['v'] >= 91
            for r in observe(item, lookup[item['source'], item['key'], item['v']], engine)]
    data = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    if args.fits:
        with args.fits.open('xb') as f:
            f.write(data)
    result = dict(sha=sha256(data).hexdigest(), n=len(rows), groups=list(summary(rows)))
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, indent=1)
        f.write('\n')
    print(result['n'], result['sha'])


if __name__ == '__main__':
    main()
