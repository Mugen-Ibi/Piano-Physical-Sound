"""R80. Development grand recordings only. No audio or per-take data written."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.attack import WINDOWS
from research.experiments.voicing07.collect import ROOT, field, sources
from research.framework.render import Batch


def levels(x, rate):
    # Same bins, window normalisation and reference as voicing07.attack.
    power = []
    for start, end in WINDOWS[1:3]:
        frame = x[round(start*rate/1000):round(end*rate/1000)]
        hz = np.fft.rfftfreq(len(frame), 1/rate)
        w = np.hanning(len(frame))
        z = (abs(np.fft.rfft(frame.T*w))**2).sum(axis=0) / (len(w)*np.sum(w*w))
        power.append([z[(hz >= 810) & (hz < 1120)].sum(), z.sum(),
                      z[(hz >= 3500) & (hz < 8500)].sum()])
    db = field.db(power)
    return db[0] - db[1, 1]


def measure(entry, renders):
    source, key, velocity, path, expected = entry
    digest = field.sha(path)
    if expected and digest != expected:
        raise ValueError('Changed development recording')
    rate, raw = field.read(path)
    target = levels(field.align(rate, raw)[0], rate)
    errors, hashes = [], []
    for render in renders:
        checksum, signal = render.tone(key, velocity)
        hashes.append(checksum)
        rate = render.descriptor['rate']
        errors.append((levels(field.align(rate, signal)[0], rate) - target).tolist())
    return dict(source=source, key=key, velocity=velocity, reference=digest, pcm=hashes, errors=errors)


def summarize(rows):
    for source in sorted({r['source'] for r in rows}):
        for lo, hi in [(81, 99), (89, 99), (100, 108)]:
            for strong in [True, False]:
                subset = [r for r in rows if r['source'] == source and lo <= r['key'] <= hi
                          and (r['velocity'] >= 91) == strong]
                if not subset:
                    continue
                x = np.array([r['errors'] for r in subset])
                band, total, air = abs(x).mean(axis=0).T.round(5).tolist()
                yield dict(source=source, keys=[lo, hi], strong=strong, n=len(x),
                           band=band, total=total, air=air,
                           band_bias=x[:, :, 0].mean(axis=0).round(5).tolist(),
                           closer=int(np.sum(abs(x[:, 1, 0]) < abs(x[:, 0, 0]))))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs=2)
    parser.add_argument('--sources', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sources(args.sources)
    renders = [Batch(lib) for lib in args.libraries]
    entries = [e for split in ('dev', 'b1') for e in field.entries(split) if 81 <= e[1] <= 108]
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda e: measure(e, renders), entries))
        mismatch = list(pool.map(lambda k: renders[0].tone(k, 102)[0] != renders[1].tone(k, 102)[0],
                                 range(21, 81)))
    data = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    result = dict(engines=list(map(field.sha, args.libraries)), backend=renders[0].descriptor['backend'],
                  n=len(rows), rows_sha256=sha256(data).hexdigest(), low_mismatch=sum(mismatch),
                  groups=list(summarize(rows)))
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        json.dump(result, out, allow_nan=False, indent=2)
        out.write('\n')
    print(result)


if __name__ == '__main__':
    main()
