"""R66. Use only existing development recordings, comparing J with S."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt, sosfiltfilt

from research.experiments.voicing07.collect import Batch, field, sources


def cycles(y, rate, f):
    # Same third-order causal bandpass starting at the detected onset in both versions.
    z = sosfilt(butter(3, (1600, 8500), btype='bandpass', fs=rate, output='sos'),
                y[:round(.101 * rate)], axis=0)
    # Interpolate just the delayed copy by a fractional sample. No inter-channel terms.
    d = rate / f
    i = int(np.floor(d))
    taps = np.arange(-8, 10)
    kernel = np.sinc(taps - (d-i)) * np.kaiser(len(taps), 8)
    kernel /= kernel.sum()
    corr = []
    for a, b in ((.002, .040), (.040, .100)):
        left, right = round(a * rate), round(b * rate) - i - 1
        x = z[left:right]
        delayed = sum(w*z[left+i+t:right+i+t] for w, t in zip(kernel, taps, strict=True))
        power = np.sqrt(np.sum(x*x) * np.sum(delayed*delayed))
        corr.append(float(np.sum(x*delayed) / power))
    return corr


def energy(y, rate, start, end):
    x = y[round(rate * start):round(rate * end)]
    freq = np.fft.rfftfreq(len(x), 1/rate)
    window = np.hanning(len(x))
    p = np.sum(abs(np.fft.rfft(x.T * window))**2, axis=0) / (len(x) * np.sum(window**2))
    return field.db([p.sum(), p[(freq >= 1600) & (freq < 3500)].sum(),
                     p[(freq >= 3500) & (freq < 8500)].sum()])


def features(rate, raw, key, fixed=None):
    y, t, _ = field.align(rate, raw)
    nominal = 440 * 2**((key - 69) / 12)
    f, _, _ = field.acoustics.estimate_partials(y, rate, nominal)
    fallback = not f or abs(1200 * np.log2(f/nominal)) > 55
    if fallback:
        f = nominal
    rho, later = cycles(y, rate, f)
    onset = round(t*rate)
    match = rho
    if fixed is not None and onset != fixed:
        z = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
        match = cycles(z[fixed:], rate, f)[0]
    ref = energy(y, rate, .040, .120)[0]
    attack, edge, air = energy(y, rate, .003, .048) - ref
    return dict(rho=rho, fixed=match, later=later, attack=attack, edge=edge, air=air,
                decay=energy(y, rate, .400, .600)[0]-ref, end=energy(y, rate, .850, 1.050)[0]-ref,
                onset=onset, f=float(f), fallback=bool(fallback))


def measure(entry, renders):
    source, key, velocity, path, expected = entry
    digest = field.sha(path)
    if expected and digest != expected:
        raise ValueError(path.name)
    values = [features(*field.read(path), key)]
    hashes = [digest]
    for render in renders:
        checksum, x = render.tone(key, velocity)
        hashes.append(checksum)
        fixed = values[1]['onset'] if len(values) > 1 else None
        values.append(features(render.descriptor['rate'], x, key, fixed))
    return dict(source=source, key=key, velocity=velocity, sha=hashes, values=values)


def group(rows):
    def vector(name):
        return np.array([[v[name] for v in row['values']] for row in rows])

    def error(name):
        x = vector(name)
        return np.mean(abs(x[:, 1:] - x[:, :1]), axis=0).round(6).tolist()

    rho = vector('rho')
    n = int(np.sum(abs(rho[:, 2]-rho[:, 0]) < abs(rho[:, 1]-rho[:, 0])))
    return dict(n=len(rows), closer=n, mean=vector('rho').mean(axis=0).round(6).tolist(),
                fallback=vector('fallback').sum(axis=0).tolist(),
                **{key: error(key) for key in ('rho', 'fixed', 'later', 'attack', 'edge', 'air', 'decay', 'end')})


def summarize(rows):
    result = {}
    for source in ('Plath', 'BiVib', 'Iowa'):
        for register, low, high in [('low', 27, 41), ('main', 42, 65), ('turn', 66, 76)]:
            for dyn, vmin, vmax in [('pp', 1, 45), ('mf', 46, 90), ('ff', 91, 127)]:
                data = [r for r in rows if r['source'] == source and low <= r['key'] <= high
                        and vmin <= r['velocity'] <= vmax]
                if data:
                    result[f'{source}-{register}-{dyn}'] = group(data)
                if source == 'BiVib' and register == 'main':
                    result[f'B1-other-main-{dyn}'] = group([r for r in data if r['key'] % 3 == 1])
    return result


def main(args):
    sources(args.sources)
    models = [Batch(x) for x in (args.before, args.after)]
    entries = [e for dataset in ('dev', 'b1') for e in field.entries(dataset) if 27 <= e[1] <= 76]
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda e: measure(e, models), entries))
    encoded = json.dumps(rows, separators=(',', ':'), allow_nan=False).encode()
    focus = {r['key']: [round(v['rho'], 6) for v in r['values']]
             for r in rows if r['source'] == 'Plath' and r['key'] in {36, 48, 60, 66, 74}}
    report = dict(n=len(rows), render=models[0].descriptor, libraries=[field.sha(p) for p in (args.before, args.after)],
                  details=sha256(encoded).hexdigest(), focus=focus, stats=summarize(rows))
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output/'details.json').write_bytes(encoded)
    (args.output/'summary.json').write_text(json.dumps(report, allow_nan=False, indent=2)+'\n', encoding='utf8')
    print(focus)
    for key, stats in report['stats'].items():
        print(key, stats['n'], stats['rho'], stats['attack'], stats['edge'], stats['air'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('output', type=Path)
    main(parser.parse_args())
