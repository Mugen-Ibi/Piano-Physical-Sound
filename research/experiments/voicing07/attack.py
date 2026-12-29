"""V07. Paired attack and decay comparison, including a fixed-onset control."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

from research.framework.render import Batch
from .collect import ROOT, field, sources

WINDOWS = [(0, 8), (3, 48), (40, 120), (400, 600), (850, 1050)]


def spectra(x, rate, k):
    # Stereo sum of Hann-windowed powers. Time windows differ in length.
    f = 440 * 2 ** ((k-69)/12)
    b = np.exp(np.interp(k, [57, 69, 81, 93, 105, 117], [-8.35, -7.202, -6.27, -5.16, -4.28, -3.68]))
    n = np.arange(1, 5)
    partial = f*n*np.sqrt((1+b*n*n)/(1+b))
    powers = []
    for start, end in WINDOWS:
        frame = x[round(start*rate/1000):round(end*rate/1000)]
        hz = np.fft.rfftfreq(len(frame), 1/rate)
        w = np.hanning(len(frame))
        z = (abs(np.fft.rfft(frame.T*w))**2).sum(axis=0) / (len(w)*np.sum(w*w))
        powers.append([z.sum(), z[hz < .65*f].sum(), z[(hz >= 1600) & (hz < 3600)].sum(),
                       z[(hz >= 3500) & (hz < 8500)].sum(),
                       *[z[abs(hz-fn) < .30*f].sum() for fn in partial]])
    db = field.db(powers)
    return db - db[2, 0]


def one(entry, renders):
    name, key, velocity, path, expected = entry
    digest = field.sha(path)
    if expected and digest != expected:
        raise ValueError(f'Changed recording {path.name}')
    rate, raw = field.read(path)
    target = spectra(field.align(rate, raw)[0], rate, key)
    row = dict(source=name, key=key, velocity=velocity, sha=digest, synth=[], error=[])
    # Do not use any result-dependent criterion to select partials.
    mask = (target[1:3, 4:] > -40)
    fixed = None
    for render in renders:
        checksum, signal = render.tone(key, velocity)
        row['synth'].append(checksum)
        rate = render.descriptor['rate']
        y = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), signal, axis=0)
        peak = np.abs(y).max(axis=1)
        onset = int(np.argmax(peak >= .12 * peak.max()))
        if fixed is None:
            fixed = onset
        diff = spectra(y[onset:], rate, key) - target
        match = diff if fixed == onset else spectra(y[fixed:], rate, key) - target
        row['error'].append(dict(attack=diff[1, 0], fixed=match[1, 0], initial=diff[0, 0],
                                 sub=diff[1, 1], edge=diff[1, 2], air=diff[1, 3],
                                 fall=diff[3, 0], late=diff[4, 0],
                                 partial=np.mean(abs(diff[1:3, 4:][mask])), shift=onset-fixed))
    return row


def summarize(rows):
    out = {}
    for name in sorted(set(r['source'] for r in rows)):
        for group, low, high, vmin, vmax in [('main', 76, 99, 91, 127), ('lighter', 76, 99, 1, 90),
                                              ('mid', 57, 68, 1, 127), ('turn', 69, 75, 1, 127),
                                              ('tip', 100, 108, 1, 127)]:
            subset = [r for r in rows if r['source'] == name and low <= r['key'] <= high
                      and vmin <= r['velocity'] <= vmax]
            if not subset:
                continue
            metrics = {'n': len(subset)}
            for metric in subset[0]['error'][0]:
                x = np.array([[e[metric] for e in r['error']] for r in subset])
                metrics[metric] = abs(x).mean(axis=0).round(5).tolist()
                if metric == 'attack':
                    metrics['bias'] = x.mean(axis=0).round(5).tolist()
                    metrics['closer'] = (abs(x) < abs(x[:, :1])).sum(axis=0).tolist()
            out[f'{name}-{group}'] = metrics
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs='+')
    parser.add_argument('--sources', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=3)
    args = parser.parse_args()
    sources(args.sources)
    args.output.mkdir(parents=True, exist_ok=False)
    renders = [Batch(lib) for lib in args.libraries]
    entries = [entry for split in ['dev', 'b1'] for entry in field.entries(split) if entry[1] >= 57]
    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(lambda entry: one(entry, renders), entries))
    known, more = [], []
    for row in rows:
        explored = row['source'] != 'BiVib' or (
            row['key'] % 3 != 1 and row['velocity'] in (34, 78, 100, 111))
        (known if explored else more).append(row)
    data = json.dumps(rows, allow_nan=False, separators=(',', ':')).encode()
    (args.output/'details.json').write_bytes(data)
    result = dict(version=1, engines=list(map(field.sha, args.libraries)), n=len(rows),
                  sha=sha256(data).hexdigest(), windows=WINDOWS,
                  pilot=summarize(known), remaining=summarize(more), all=summarize(rows))
    with (args.output/'attack.json').open('x', encoding='utf8') as out:
        json.dump(result, out, allow_nan=False, indent=2)
        out.write('\n')
    for group, table in result['all'].items():
        print(group, table['n'], table['attack'], table['fixed'], table['initial'])


if __name__ == '__main__':
    main()
