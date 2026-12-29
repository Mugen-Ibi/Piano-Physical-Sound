"""R69. Existing development single notes only. No audio is written."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.experiments.onset66.measure import cycles, energy
from research.experiments.voicing07.collect import Batch, field, sources


def feature(rate, raw, key):
    y, t, _ = field.align(rate, raw)
    nominal = 440 * 2**((key - 69) / 12)
    f, b, _ = field.acoustics.estimate_partials(y, rate, nominal)
    fallback = not f or abs(1200*np.log2(f/nominal)) > 55
    if fallback:
        f = nominal
    n = np.arange(1, 8)
    targets = n * f * np.sqrt(1 + (b or 0)*(n*n-1))
    ref = energy(y, rate, .040, .120)[0]
    attack, edge, air = energy(y, rate, .003, .048) - ref
    rho, _ = cycles(y, rate, f)
    h67, erb, level = [], [], []
    for start, end in ((.03, .16), (.23, .38), (.72, .91)):
        frame = y[round(start * rate):round(end * rate)]
        p = (abs(np.fft.rfft(frame.T * np.hanning(len(frame))))**2).sum(axis=0) / len(frame)**2
        hz = np.fft.rfftfreq(len(frame), 1 / rate)
        partial = [p[abs(hz-ft) < min(.38*f, 2/(end-start)+.008*ft)].sum() for ft in targets]
        h67.append(field.db(sum(partial[5:7]))-field.db(sum(partial[:4])))
        level.append(field.db(np.mean(frame**2)))
        erb.append(np.maximum(-55., field.db(field.frame(frame, rate)[0])))
    return dict(fallback=bool(fallback), missing_b=b is None, t=t, h67=h67[0], attack=attack, edge=edge,
                air=air, rho=rho, level=level[0], decay=(np.array(level[1:])-level[0]).tolist(),
                partial_change=(np.array(h67[1:])-h67[0]).tolist(), spectrum=erb[0].tolist(),
                colour=(np.array(erb[1:])-erb[0]).tolist())


def measure(entry, models):
    source, key, velocity, path, expected = entry
    digest = field.sha(path)
    if expected and digest != expected:
        raise ValueError(path.name)
    values = [feature(*field.read(path), key)]
    hashes = [digest]
    for model in models:
        checksum, raw = model.tone(key, velocity)
        hashes.append(checksum)
        values.append(feature(model.descriptor['rate'], raw, key))
    return dict(source=source, key=key, velocity=velocity, sha=hashes, values=values)


def vector(rows, name):
    return np.array([[v[name] for v in r['values']] for r in rows])


def stats(rows):
    def error(name):
        m = vector(rows, name)
        e = abs(m[:, 1:]-m[:, :1])
        return e.reshape(len(rows), 3, -1).mean(axis=(0, 2)).round(5).tolist()
    h = vector(rows, 'h67')
    e = h[:, 1:]-h[:, :1]
    levels = vector(rows, 'level')
    return dict(n=len(rows), mean=h.mean(axis=0).round(5).tolist(),
                wins=(abs(e[:, 1:]) < abs(e[:, :1])).sum(axis=0).tolist(),
                change=(levels[:, 2:]-levels[:, 1:2]).mean(axis=0).round(5).tolist(),
                missing_b=vector(rows, 'missing_b').sum(axis=0).tolist(),
                fallback=vector(rows, 'fallback').sum(axis=0).tolist(),
                **{k: error(k) for k in ('h67', 'attack', 'edge', 'air', 'rho',
                                          'spectrum', 'colour', 'partial_change', 'decay')})


def summarize(rows):
    groups = {}
    for source in ('Plath', 'BiVib', 'Iowa'):
        for name, lo, hi in (('low', 31, 44), ('main', 45, 66), ('upper', 67, 76)):
            all_rows = [r for r in rows if r['source'] == source and lo <= r['key'] <= hi]
            for label, a, b in [('p', 1, 45), ('m', 46, 90), ('f', 91, 127)]:
                subset = [r for r in all_rows if a <= r['velocity'] <= b]
                if subset:
                    groups[f'{source}-{name}-{label}'] = stats(subset)
            if source == 'BiVib' and name == 'main':
                for velocity in (34, 67, 100):
                    subset = [r for r in all_rows if r['velocity'] == velocity]
                    groups[f'B1-all-{velocity}'] = stats(subset)
                    for label, rem in (('initial', False), ('additional', True)):
                        groups[f'B1-{label}-{velocity}'] = stats([r for r in subset if (r['key'] % 3 == 1) == rem])
    return groups


def encode_summary(report):
    rows = [json.dumps(k)+': '+json.dumps(v, allow_nan=False) for k, v in report['groups'].items()]
    meta = {k: v for k, v in report.items() if k != 'groups'}
    return json.dumps(meta, allow_nan=False)[:-1]+', "groups": {\n  '+',\n  '.join(rows)+'\n}}\n'


def main(args):
    sources(args.sources)
    paths = [args.libraries / f'{s}.dll' for s in 'JIV']
    models = [Batch(p) for p in paths]
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 31 <= e[1] <= 76]
    args.output.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda e: measure(e, models), entries))
    encoded = json.dumps(rows, separators=(',', ':'), allow_nan=False).encode()
    (args.output/'details.json').write_bytes(encoded)
    focus = {r['key']: [round(v['h67'], 5) for v in r['values']]
             for r in rows if r['source'] == 'Plath' and r['key'] in {36, 48, 60, 66, 74}}
    report = dict(n=len(rows), libraries=list(map(field.sha, paths)), render=models[0].descriptor,
                  details=sha256(encoded).hexdigest(), focus=focus, groups=summarize(rows))
    (args.output/'summary.json').write_text(encode_summary(report), encoding='utf8')
    print(focus)
    for key, result in report['groups'].items():
        print(key, result['n'], result['h67'], result['spectrum'], result['colour'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('libraries', type=Path)
    parser.add_argument('output', type=Path)
    main(parser.parse_args())
