"""Paired dip timing across keys. Development stereo recordings only."""
import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path

import numpy as np

from research.experiments.tail86.measure import Batch, field, sources, trace, WINDOWS

TIMES = np.arange(200, 1601, 20)
Z = TIMES - TIMES.mean()


def observe(entry, engines):
    source, key, v, path, pin = entry
    raw = field.read(path)
    if np.array_equal(raw[1][:, 0], raw[1][:, 1]):
        return None
    digests = [field.sha(path)]
    if pin and pin != digests[0]:
        raise ValueError('Reference changed')
    signals = [raw]
    for engine in engines:
        digest, x = engine.tone(key, v)
        signals.append((engine.descriptor['rate'], x))
        digests.append(digest)
    panel = {}
    for width in WINDOWS:
        y = [trace(rate, x, key, width, times=TIMES) for rate, x in signals]
        for label, ch in [('stereo', 0), ('mono', 1)]:
            margin = np.array([t[1][:, 0, ch] for t in y])
            if (margin[:, 0] >= 20).all() and (np.mean(margin >= 10, axis=1) >= .9).all():
                panel[width, label] = np.array([t[0][:, 0, ch] for t in y])
    return (source, key, v, digests), panel


def compare(x, y):
    def metrics(d):
        centered = d - d.mean(axis=-1, keepdims=True)
        residual = centered - (centered @ Z)[..., None] * Z / (Z @ Z)
        energy = np.linalg.norm(residual, axis=-1, keepdims=True)
        if np.any(energy < 1.e-7):
            raise ValueError('Undefined correlation for a straight line')
        dip = np.minimum(d[..., :-20], d[..., 20:]) - d[..., 10:-10]
        return residual / energy, np.maximum(dip, 0)

    a, u = metrics(x)
    b, v = metrics(y)
    depth = np.minimum(u, v).max(axis=-1)
    return np.stack([(a * b).sum(axis=-1), depth], axis=-1)


def group(i, j):
    if 74 <= i < j <= 76 or 80 <= i < j <= 82:
        return 'close'
    if 3 <= j - i <= 7:
        if 70 <= i < j <= 88:
            return 'chord'
        if 58 <= i < j <= 69:
            return 'lower'
    return None


def summarize(by_key, width, channel):
    pairs = defaultdict(list)
    for i, j in combinations(sorted(by_key), 2):
        name = group(i, j)
        if name:
            x = [compare(a, b) for a, b in product(by_key[i], by_key[j])]
            pairs[name].append((i, j, np.median(x, axis=0)))
    for name, items in sorted(pairs.items()):
        val = np.stack([x for _, _, x in items])
        diff = val[:, 1:] - val[:, :1]
        yield dict(width=width, channel=channel, band=name, pairs=len(items), keys=sorted(by_key),
                   median=np.median(val, axis=0).round(5).tolist(),
                   delta=np.median(diff, axis=0).round(5).tolist(),
                   larger=(diff[:, 0] > 0).sum(axis=0).tolist(),
                   close=[[i, j, x.round(5).tolist()] for i, j, x in items] if name == 'close' else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('recordings', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--traces', type=Path)
    args = parser.parse_args()
    sources(args.recordings)
    engines = Batch(args.library), Batch(args.library, controls={'room': 0.})
    digest = field.sha(args.library)
    hashes, counts, data = [], defaultdict(int), defaultdict(lambda: defaultdict(list))
    for split, source in [('dev', 'Plath'), ('b1', 'BiVib')]:
        for item in field.entries(split):
            name, key, v = item[:3]
            if name != source or not (58 <= key <= 88 and v >= 91):
                continue
            outcome = observe(item, engines)
            if outcome is None:
                continue
            counts[name] += 1
            report, panel = outcome
            hashes.append(report)
            for (width, channel), curves in panel.items():
                data[name, width, channel][key].append(curves)
    groups = []
    archive = {}
    for (name, width, channel), tracks in data.items():
        groups.extend(dict(source=name, **g) for g in summarize(tracks, width, channel))
        for k, curves in tracks.items():
            archive[f'{name}_{width}_{channel}_{k}'] = np.stack(curves)
    if args.traces:
        with args.traces.open('xb') as f:
            np.savez_compressed(f, **archive)
    result = dict(library=digest, recordings=counts,
                  control=sha256(json.dumps(hashes, separators=(',', ':')).encode()).hexdigest(), groups=groups)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    print(digest, counts, len(groups))


if __name__ == '__main__':
    main()
