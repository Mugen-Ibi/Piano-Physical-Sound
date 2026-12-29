"""R83. Motion of upper partials and changes within a stereo image."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch


def features(x, rate, key, width):
    """One Hermitian two-channel covariance per partial and frame."""
    f = 440 * 2**((key-69)/12)
    centers = np.arange(120, 1201, 40)
    starts = np.rint((centers-width/2)*rate*.001).astype(int)
    n = round(rate*width*.001)
    taper = np.hanning(n)
    z = np.fft.rfft(x[starts[:, None]+np.arange(n)]*taper[None, :, None], axis=1)
    hz = np.fft.rfftfreq(n, 1/rate)
    power, motion = [], []
    for h in range(1, 9):
        p = z[:, abs(hz-h*f) < f*.37]
        m = np.einsum('tcj,tck->tjk', p, p.conj())
        trace = np.trace(m, axis1=1, axis2=2).real
        # Distance between two trace-normalized two-channel matrices.
        # A common complex gain drops out, including any phase rotation.
        rho = m/np.maximum(trace, 1.e-22)[:, None, None]
        step = np.sqrt(.5*np.sum(abs(np.diff(rho, axis=0))**2, axis=(1, 2)))
        motion.append(step.mean())
        power.append(trace)
    power = np.asarray(power)
    valid = power.mean(axis=1) >= power.mean(axis=1).max()*1.e-4
    db = 10*np.log10(np.maximum(1.e-22, power))
    relative = db-10*np.log10(np.maximum(1.e-22, power.sum(axis=0)))
    recovery = (db-np.minimum.accumulate(db, axis=1)).max(axis=1)
    return valid, np.stack([relative.std(axis=1), recovery, motion], axis=1)


def measure(entry, engines):
    dataset, key, velocity, path, pin = entry
    checksum = field.sha(path)
    if pin and pin != checksum:
        raise ValueError('Reference digest mismatch')
    rate, raw = field.read(path)
    if np.array_equal(raw[:, 0], raw[:, 1]):
        return None
    signals = [(field.align(rate, raw)[0], rate)]
    digests = [checksum]
    for engine in engines:
        checksum, signal = engine.tone(key, velocity)
        rate = engine.descriptor['rate']
        signals.append((field.align(rate, signal)[0], rate))
        digests.append(checksum)
    rows = []
    for width in [100, 140]:
        valid, features_by_source = zip(*(features(x, fs, key, width) for x, fs in signals))
        for offset in [0, 4]:
            group = slice(offset, offset+4)
            keep = np.all(valid, axis=0)[group]
            if np.sum(keep) < 2:
                continue
            data = np.stack(features_by_source)[:, group][:, keep, :]
            if not np.isfinite(data).all():
                raise ValueError('Bad partial')
            rows.append(dict(width=width, partial=offset+1, n=int(np.sum(keep)),
                             values=np.median(data, axis=1).tolist()))
    return dict(dataset=dataset, key=key, velocity=velocity, sha=digests, rows=rows)


def summarize(rows):
    for lo, hi in [(46, 57), (58, 69), (70, 81), (82, 88)]:
        for name in sorted(set(r['dataset'] for r in rows)):
            for loud in (True, False):
                for width in [100, 140]:
                    for partial in [1, 5]:
                        group = {}
                        for r in rows:
                            k = r['key']
                            if (not lo <= k <= hi or r['dataset'] != name or
                                    (r['velocity'] >= 91) != loud):
                                continue
                            for v in r['rows']:
                                if v['width'] == width and v['partial'] == partial:
                                    group.setdefault(k, []).append(v['values'])
                        if not group:
                            continue
                        by_key = np.stack([np.median(x, axis=0) for x in group.values()])
                        novel = np.array([k not in (48, 60, 72) for k in group])
                        def reduce(x):
                            if not len(x):
                                return None
                            ref = x[:, 0:1]
                            residual = np.median(x[:, 1:]-ref, axis=0)
                            if np.any(ref[:, :, 2] <= 0):
                                raise ValueError("No reference stereo motion")
                            ratio = np.median(x[:, 1:, 2]/ref[:, :, 2], axis=0)
                            return dict(n=len(x), delta=residual.round(5).tolist(),
                                        ratio=ratio.round(5).tolist())
                        yield dict(keys=[lo, hi], source=name, strong=loud, width=width,
                                   partial=partial, all=reduce(by_key), no_pilot=reduce(by_key[novel]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('sources', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sources(args.sources)
    engines = [Batch(args.library), Batch(args.library, controls={'room': 0.})]
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 46 <= e[1] <= 88]
    with ThreadPoolExecutor(3) as pool:
        rows = [row for row in pool.map(lambda e: measure(e, engines), entries) if row is not None]
    digest = sha256(json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()).hexdigest()
    result = dict(library=field.sha(args.library), n=len(rows), rows=digest, groups=list(summarize(rows)))
    with args.output.open('x', encoding='utf8', newline='\n') as stream:
        json.dump(result, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')
    print(result['n'], digest)


if __name__ == '__main__':
    main()
