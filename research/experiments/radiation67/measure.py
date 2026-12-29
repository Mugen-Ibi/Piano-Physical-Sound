"""R67. Stereo measurements of known local development recordings and native outputs."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from research.experiments.voicing07.collect import field
from research.framework.native import Engine

WINDOWS = ((0, 20), (20, 100), (300, 480), (850, 1050))
TAGS = 'JCD'


def describe(rate, x):
    levels, bands = [], []
    for a, b in WINDOWS:
        block = x[round(a*rate/1000):round(b*rate/1000)]
        levels.append(field.db(np.mean(block**2)))
        fine, broad, _ = field.frame(block, rate)
        left, right, real, imag = broad.T
        power = np.maximum(1.e-30, left+right)
        c = (real + 1j*imag) / np.sqrt(np.maximum(1.e-30, left*right))
        bands.append(dict(coh=abs(c), erbs=np.maximum(-55., field.db(fine)), band=field.db(power),
                          side=field.db(.5-real/power), mono=field.db(.5+real/power)))
    return np.array(levels)-levels[1], bands


def compare(ref, test):
    levels = abs(ref[0]-test[0])
    out = dict(attack=levels[0], early=levels[2], late=levels[3])
    for j, tag in enumerate(('start', 'body', 'hold')):
        target, result = ref[1][j], test[1][j]
        # Select bands on reference power only, within each time window.
        valid = target['band'] >= -35
        if valid[5]:
            out[tag] = abs(result['coh'][5] - target['coh'][5])
            if j == 1:
                out['magnitude'] = result['coh'][5]
                out['reference'] = target['coh'][5]
        if j == 1:
            out['erb'] = np.mean(abs(result['erbs']-target['erbs']))
            for key in ('side', 'mono', 'band'):
                out[key] = np.mean(abs(result[key]-target[key])[2:7][valid[2:7]])
    return out


def entries(root):
    for k in range(24, 76):
        if k % 3 != 1:
            yield 'P', k, 102, root/f'build-grand/ref/plath/{k}-f.wav'
        for v in (100, 67, 34):
            yield f'Y{v}', k, v, root/f'build-rd-ref/bivib/open/{k}-{v}.wav'


def review(root, engines):
    rows, digest = [], sha256()
    for tag, key, v, path in entries(root):
        digest.update(field.sha(path).encode('ascii'))
        rate, ref = field.read(path)
        target = describe(rate, field.align(rate, ref)[0])
        # Post-hoc sensitivity only. The initial table includes these notes.
        duplicate = np.array_equal(ref[:, 0], ref[:, 1])
        if duplicate:
            _, all_samples = wavfile.read(path)
            duplicate = np.array_equal(all_samples[:, 0], all_samples[:, 1])
        row = dict(tag=tag, key=key, onset=[], stats=[], duplicate=duplicate)
        for engine in engines:
            raw = engine.tone(key, v)
            digest.update(raw.tobytes())
            x = sosfiltfilt(butter(3, 20, 'highpass', fs=48000, output='sos'), raw, axis=0)
            peak = abs(x).max(axis=1)
            onset = int(np.argmax(peak >= .12*peak.max()))
            if not 0 < peak.max() <= .991 or len(x)-onset < 50400:
                raise ValueError('Unexpected synthesis')
            row['onset'].append(onset)
            result = compare(target, describe(48000, x[onset:]))
            fixed = row['onset'][0]
            if 'body' in result:
                result['fixed'] = (result['body'] if fixed == onset else
                                   compare(target, describe(48000, x[fixed:]))['body'])
            row['stats'].append(result)
        rows.append(row)
    return rows, digest.hexdigest()


def summarize(rows):
    out = dict(n=len(rows), changed_onset=np.count_nonzero(np.array([r['onset'] for r in rows])
                                                          != np.array([r['onset'][0] for r in rows])[:, None],
                                                          axis=0).tolist())
    for metric in ('start', 'body', 'fixed', 'hold', 'reference', 'magnitude', 'attack', 'early', 'late',
                   'erb', 'side', 'mono', 'band'):
        vals = np.array([[s[metric] for s in r['stats']] for r in rows if metric in r['stats'][0]])
        out[metric] = vals.mean(axis=0).round(6).tolist() if len(vals) else []
        if metric in ('start', 'body', 'hold'):
            out[metric+'_n'] = len(vals)
        if metric == 'body':
            out['closer_d'] = sum(int(a > b) for a, _, b in vals)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        engines = [stack.enter_context(Engine(Path(f'build-{t}/Release/atelier_engine.dll'))) for t in TAGS]
        rows, digest = review(args.sources, engines)
    result = dict(order=list(TAGS), digest=digest)
    for tag in ('P', 'Y100', 'Y67', 'Y34'):
        selected = [r for r in rows if r['tag'] == tag]
        by_range = dict(all=selected, bass=[r for r in selected if r['key'] <= 44],
                        middle=[r for r in selected if r['key'] >= 45])
        result[tag] = {k: summarize(v) for k, v in by_range.items()}
        if any(r['duplicate'] for r in selected):
            result[tag]['duplicate_keys'] = [r['key'] for r in selected if r['duplicate']]
            result[tag]['stereo_only'] = summarize([r for r in selected if not r['duplicate']])
        print(tag, result[tag]['all'])
    with args.output.open('x', encoding='utf8') as out:
        json.dump(result, out, allow_nan=False, indent=1)
        out.write('\n')


if __name__ == '__main__':
    main()
