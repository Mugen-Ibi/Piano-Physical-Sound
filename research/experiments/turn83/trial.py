"""Compare three stereo radiation projections on the R83 development panel."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .measure import Batch, field, features, sources


def auxiliary(y, rate):
    def band(a, b):
        return y[round(rate*a/1000):round(rate*b/1000)]

    def db(x):
        power = np.square(x).mean()
        if power <= 0:
            raise ValueError('Zero channel or missing side')
        return 10*np.log10(power)

    def stereo(x):
        l, r = x.T
        return [db((l-r)*.5)-db(x), db((l+r)*.5)-db(x), db(l)-db(r)]

    level = db(band(40, 120))
    return [*stereo(band(20, 200)), *stereo(band(300, 1200)),
            db(band(0, 20))-level, db(band(300, 1200))-level]


def take(entry, engines):
    name, key, velocity, path, pin = entry
    raw_id = field.sha(path)
    if pin and raw_id != pin:
        raise ValueError('Unexpected recording')
    rate, raw = field.read(path)
    if np.array_equal(raw[:, 0], raw[:, 1]):
        return None
    signals = [(field.align(rate, raw)[0], rate)]
    hashes = [raw_id]
    for model in engines:
        digest, audio = model.tone(key, velocity)
        rate = model.descriptor['rate']
        signals.append((field.align(rate, audio)[0], rate))
        hashes.append(digest)
    features_db = np.array([auxiliary(x, r) for x, r in signals])
    errors = []
    for width in [100, 140]:
        keep, observations = zip(*(features(x, r, key, width) for x, r in signals))
        valid = np.all(keep, axis=0)[:4]
        if np.sum(valid) < 2:
            raise ValueError('Insufficient shared components')
        motion = np.median(np.stack(observations)[:, :4, 2][:, valid], axis=1)
        if np.any(motion <= 0):
            raise ValueError('Undefined stereo ratio')
        errors.append(np.log2(motion[1:]/motion[0]).tolist())
    return dict(key=key, name=name, v=velocity, hashes=hashes, log_error=errors,
                auxiliary=(features_db[1:]-features_db[0]).tolist())


def groups(rows):
    for lo, hi in [(46, 57), (58, 69)]:
        for name in ('BiVib', 'Plath', 'Iowa'):
            for loud in [True, False]:
                part = [r for r in rows if lo <= r['key'] <= hi and r['name'] == name
                        and (r['v'] >= 91) == loud]
                if not part:
                    continue
                keys = sorted({r['key'] for r in part})
                e = np.stack([np.median([abs(np.array(r['log_error'])) for r in part if r['key'] == k],
                                        axis=0) for k in keys])
                mae = np.median(e, axis=0)
                delta = np.mean(abs(np.array([r['auxiliary'] for r in part])), axis=0)
                yield dict(keys=[lo, hi], source=name, strong=loud, takes=len(part), count=len(keys),
                           motion=mae.round(6).tolist(), auxiliary=delta.round(6).tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('libraries', type=Path, nargs=3)
    args = parser.parse_args()
    sources(args.sources)
    engines = [Batch(lib) for lib in args.libraries]
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 46 <= e[1] <= 69]
    with ThreadPoolExecutor(3) as pool:
        rows = [row for row in pool.map(lambda e: take(e, engines), entries) if row is not None]
    digest = sha256(json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()).hexdigest()
    result = dict(n=len(rows), engines=[field.sha(p) for p in args.libraries], rows=digest, groups=list(groups(rows)))
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, allow_nan=False, indent=1)
        f.write('\n')
    print(result['n'], result['rows'])


if __name__ == '__main__':
    main()
