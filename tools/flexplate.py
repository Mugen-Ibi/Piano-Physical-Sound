"""R21. Analyze synthetic plate ports and paired development/check renders.

Reads simulated CUDA solutions and matching Q23 files in the
experimental tree. No measured response enters the synthesis pipeline.
"""
import argparse
import json
from pathlib import Path

import numpy as np

import field_compare as fc
import field_study as fs


BANDS = [(40, 125), (125, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 8000)]


def mismatch(target, centre):
    """Energy fraction orthogonal to a stereo vector with arbitrary complex gain."""
    dot = np.sum(target * centre.conj(), axis=-1)
    energy = np.sum(abs(target)**2, axis=-1)
    norm = np.sum(abs(centre)**2, axis=-1)
    return np.maximum(0., energy - abs(dot)**2 / np.maximum(norm, 1e-30)).sum() / energy.sum()


def transfer(x):
    if x.ndim != 3 or x.shape[1:] != (8, 2) or not np.isfinite(x).all():
        raise ValueError('Expected eight finite L/R ports')
    hz = np.fft.rfftfreq(65536, 1/48000)
    fft = np.fft.rfft(x, n=65536, axis=0)
    power = np.sum(x*x, axis=2)
    onset = (np.cumsum(power, axis=0) >= .001 * power.sum(axis=0)).argmax(axis=0)
    bands = {}
    for low, high in BANDS:
        h = fft[(hz >= low) & (hz < high)]
        # Real, frequency-independent forces at the two fixed ports, fitted
        # separately per band. Negative weights are allowed as a lower bound.
        vectors = h.transpose(0, 2, 1).reshape(-1, 8)
        y = np.concatenate((vectors.real, vectors.imag))
        fit = y[:, :2] @ np.linalg.lstsq(y[:, :2], y[:, 2:], rcond=None)[0]
        residual = np.sum((y[:, 2:] - fit)**2, axis=0) / np.sum(y[:, 2:]**2, axis=0)
        stereo = [mismatch(h[:, j], h[:, c]) for j, c in enumerate((0, 1, 0, 1, 1, 1), start=2)]
        bands[str(low)] = dict(real_two=residual.tolist(), complex_own=stereo,
                               rms=np.sqrt(np.mean(abs(h)**2, axis=(0, 2))).tolist())
    return dict(onset_samples=onset.tolist(), max_dc=float(abs(x.sum(axis=0)).max()),
                energy=power.sum(axis=0).tolist(), bands=bands)


def midpoints(x):
    """Targets 8..13 are separate CUDA runs half-way between neighbouring ports."""
    hz = np.fft.rfftfreq(65536, 1/48000)
    fft = np.fft.rfft(x, n=65536, axis=0)
    result = {}
    for low, high in BANDS:
        h = fft[(hz >= low) & (hz < high)]
        a = h[:, [2, 3, 0, 5, 1, 7]]
        b = h[:, [0, 5, 4, 7, 6, 1]]
        target = h[:, 8:]
        fixed = h[:, [0, 1, 0, 1, 1, 1]]
        interp = (a + b)/2
        results = {}
        for name, guess in [('fixed', fixed), ('linear', interp), ('power', interp*np.sqrt(2))]:
            dims = (0, 2)
            energy = np.sum(abs(target)**2, axis=dims)
            difference = np.sum(abs(target-guess)**2, axis=dims)/energy
            levels = fs.db(np.sum(abs(guess)**2, axis=dims)/energy)
            image = [mismatch(target[:, j], guess[:, j]) for j in range(6)]
            results[name] = dict(error=float(difference.mean()), stereo=float(np.mean(image)),
                                 mae=float(abs(levels).mean()), bias=float(levels.mean()))
        result[str(low)] = results
    return result


def check_moment(fixed, torque):
    hz = np.fft.rfftfreq(65536, 1/48000)
    f = np.fft.rfft(fixed, n=65536, axis=0)
    t = np.fft.rfft(torque, n=65536, axis=0)
    results = {}
    for low, high in BANDS:
        ix = (hz >= low) & (hz < high)
        vals = []
        for j in range(2):
            a, b = f[ix, j], t[ix, j]
            vals.append(dict(relative_db=fs.db(np.sum(abs(b)**2)/np.sum(abs(a)**2)), stereo=mismatch(b, a)))
        results[str(low)] = vals
    power = (torque**2).sum(axis=2)
    onset = (np.cumsum(power, axis=0) >= .001 * power.sum(axis=0)).argmax(axis=0)
    return dict(bands=results, onset_samples=onset.tolist(), max_dc=float(abs(torque.sum(axis=0)).max()),
                tap0=float(np.max(abs(torque[0]))), energy=power.sum(axis=0).tolist())


def board(root):
    raw = [root/f'p{i}.bin' for i in range(7)]
    baked = [root/f'src/p{i}.inc' for i in range(7)] + [root/'src/moment.inc']
    if fs.sha(baked[0]) != fs.sha(root/'src/board.inc'):
        raise ValueError('Fixed pair differs from stock Q23')
    a = np.stack([np.fromfile(p, '<f4').astype(float).reshape(28800, 4) for p in raw], axis=1)
    b = np.stack([np.fromstring(''.join(p.read_text(encoding='ascii').splitlines()[2:]).rstrip(','),
                               sep=',').reshape(12288, 4) for p in baked], axis=1)
    return dict(hashes={p.name: fs.sha(p) for p in raw+baked+[root/'p7.bin']},
                moment=check_moment(b[:, 0].reshape(-1, 2, 2)/2**23, b[:, 7].reshape(-1, 2, 2)/2**23),
                raw=transfer(a[:, :4].reshape(-1, 8, 2)),
                midway=midpoints(b[:, :7].reshape(-1, 14, 2)/2**23),
                baked=transfer(b[:, :4].reshape(-1, 8, 2)/2**23))


def indicators(y):
    l, r, c, q = y['field'][:5].transpose(2, 0, 1)
    power = np.maximum(l+r, 1e-30)
    return dict(width=fs.db(.5-c/power), mono=fs.db(.5+c/power), ild=abs(fs.db(l)-fs.db(r)),
                real=2*c/power, imag=2*abs(q)/power, band=fs.db(power))


def field(paths):
    if len(set(p.name for p in paths)) != len(paths):
        raise ValueError("Use distinct input names")
    reports = [json.loads((p/'field.json').read_bytes()) for p in paths]
    split = reports[0]['split']
    if split not in ('dev', 'check'):
        raise ValueError('Use development or known check only')
    for other in reports:
        fc.descriptors(reports[0], other)
    tables = [fc.index(r) for r in reports]
    items = list(fs.entries(split))
    if set(tables[0]) != {(s, k, v) for s, k, v, *_ in items}:
        raise ValueError('Source set changed')

    def read(path, digest):
        if fs.sha(path) != digest:
            raise ValueError(f'Changed file {path}')
        return indicators(fs.analyze(*fs.read(path)))

    out = {}
    for s, k, v, ref, digest in items:
        key = s, k, v
        target = read(ref, tables[0][key]['source'])
        if digest and digest != tables[0][key]['source']:
            raise ValueError('Changed reference')
        gate = target['band'] >= -30
        attack = np.arange(5)[:, None] == 0
        high = fs.BANDS[None, :-1] >= 1000
        active = fs.BANDS[None, :-1] < 8000
        zones = dict(attack=gate & attack & high & active,
                     low=gate & ~attack & ~high,
                     high=gate & ~attack & high & active)
        for p, table in zip(paths, tables, strict=True):
            row = table[key]
            test = read(p/f'{k}-{v}.wav', row['synth'])
            values = out.setdefault(p.name, {}).setdefault(s, {})
            for zone, use in zones.items():
                if not use.any():
                    continue
                bucket = values.setdefault(zone, [])
                bucket.append((k, v, [np.mean(np.abs(a[use] - test[name][use])) for name, a in target.items()]))
    for variant in reversed(list(out)):
        groups = out[variant]
        for instrument, group in groups.items():
            for name, bucket in group.items():
                values = np.mean([w for k, v, w in bucket], axis=0)
                item = dict(n=len(bucket), **dict(zip(target, values, strict=True)))
                if variant != paths[0].name and name == "high":
                    original = out[paths[0].name][instrument][name]
                    pairs = []
                    for (k, v, a), (key, vel, b) in zip(original, bucket, strict=True):
                        if (k, v) != (key, vel):
                            raise ValueError('Changed reference gate')
                        pairs.append((k, v, dict(zip(target, zip(a, b, strict=True), strict=True))))
                    item['paired'] = fc.describe(pairs, ['width', 'mono', 'ild'])
                group[name] = item
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board', type=Path)
    parser.add_argument('--field', type=Path, nargs='+')
    parser.add_argument('--out', type=Path, required=True)
    a = parser.parse_args()
    results = {}
    if a.board:
        results['plate'] = board(a.board)
    if a.field:
        results['spatial'] = field(a.field)
    with a.out.open('x', encoding='utf8') as output:
        json.dump(results, output, indent=2, allow_nan=False)
        output.write('\n')
