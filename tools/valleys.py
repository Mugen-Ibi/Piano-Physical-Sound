
"""Off-partial energy and diffuse spectral floor of individual key strikes.

Both may include unmodelled modes, beating, room decay, and noise. Report
absolute ratios to the early tone, together with a preroll eligibility mask.
The filter and mask are applied before seeing any candidate's results.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.signal.windows import blackmanharris

import field_study as field
from acoustics import estimate_partials

WINDOWS = ((0, 40), (40, 140), (160, 360), (400, 700), (800, 1200), (1400, 1800), (2000, 2400))
RANGES = ((40, 400), (400, 1200), (1200, 2400), (2400, 4800), (4800, 9600), (9600, 15500))


def spectrum(fs, y):
    w = blackmanharris(len(y))
    n = 2**int(np.ceil(np.log2(2*len(y))))
    p = np.mean(abs(np.fft.rfft(y.T*w, n=n))**2, axis=0) * (2/(n*np.sum(w*w)))
    return np.fft.rfftfreq(n, 1/fs), p


def analyze(fs, wave, midi):
    aligned, onset, _ = field.align(fs, wave)
    nominal = 440 * 2**((midi-69)/12)
    pitch, stiffness, count = estimate_partials(aligned, fs, nominal)
    body = np.mean(aligned[round(.02*fs):round(.2*fs)]**2)
    if body < 1.e-18:
        raise ValueError('Invalid early power')
    result = dict(onset=onset, pitch=pitch, B=stiffness, count=count)
    # Use a separate, early pre-attack slice; never substitute the tail for silence.
    def level(power):
        return float(max(-125., field.db(power/body)))
    def background():
        if onset < .090:
            return None
        s = round((onset-.090)*fs)
        h = sosfiltfilt(butter(3, 20, 'highpass', fs=fs, output='sos'), wave, axis=0)
        hz, p = spectrum(fs, h[s:s+round(.060*fs)])
        return [level(p[(hz >= a) & (hz < b)].sum()) for a, b in RANGES]
    result['preroll'] = background()
    result['bands'] = []
    for x, y in WINDOWS:
        hz, p = spectrum(fs, aligned[round(x*fs/1000):round(y*fs/1000)])
        # Retain all wavelengths for the band floor. For a separate
        # measure, exclude bins within the fitted partial main lobes.
        outside = np.zeros_like(hz, dtype=bool)
        if pitch and abs(1200*np.log2(pitch/nominal)) <= 55:
            n = np.arange(1, 129)
            b = stiffness or 0.
            partials = pitch*n*np.sqrt((1 + b*n*n)/(1+b))
            right = np.clip(np.searchsorted(partials, hz), 1, len(n)-1)
            distance = np.minimum(abs(hz-partials[right]), abs(hz-partials[right-1]))
            spread = (4000/(y-x) + np.maximum(4, .006*hz))
            outside = (distance > spread) & (hz < partials[-1])
            if not b:
                # A high note may not resolve three partials. Stay below
                # the second partial in lieu of guessing its stiffness.
                outside &= hz < 1.85*pitch
        row = []
        for a, b in RANGES:
            segment = (hz >= a) & (hz < b)
            mask = outside & segment
            power = p[segment]
            # An inter-percentile floor is robust to isolated peaks.
            # No assumption that this floor is Gaussian or incoherent.
            q25 = np.quantile(power, .25)
            row.append(dict(total=level(power.sum()), floor=level(q25*power.size),
                            outside=level(p[mask].sum()) if mask.sum() >= .25*len(power) else None))
        result['bands'].append(row)
    return result


def summarize(rows, min_snr=10):
    out = {}
    for feature in ('total', 'floor', 'outside'):
        values = []
        for j, (a, b) in enumerate(WINDOWS):
            bands = []
            for i in range(len(RANGES)):
                all_pairs = []
                selected = []
                for r in rows:
                    pre = r['real']['preroll']
                    x, y = (r[key]['bands'][j][i][feature] for key in ('real', 'synth'))
                    if x is not None and y is not None:
                        all_pairs.append((x, y))
                        if pre is not None and x >= pre[i]+min_snr:
                            selected.append((x, y))
                def info(pairs):
                    if not pairs:
                        return dict(n=0)
                    ref, synth = np.array(pairs).T
                    return dict(n=len(ref), real=np.median(ref), synth=np.median(synth),
                                bias=np.mean(synth-ref), mae=np.mean(abs(synth-ref)))
                bands.append(dict(full=info(all_pairs), above=info(selected)))
            values.append(bands)
        out[feature] = values
    return out


def report(folder, workers, cache=None):
    raw = json.loads((folder/'field.json').read_text(encoding='utf8'))
    split = raw['split']
    if split not in ('dev', 'check'):
        raise ValueError('Use only listed development and repeat diagnostics')
    refs = {(name, k, v): path for name, k, v, path, _ in field.entries(split)}
    previous = {}
    if cache:
        saved = json.loads(cache.read_text(encoding='utf8'))
        if saved['version'] != 1 or saved['split'] != split:
            raise ValueError('Incompatible reference cache')
        previous = {row['source']: row['real'] for row in saved['rows']}

    def one(row):
        inst, k, v = row['instrument'], row['key'], row['velocity']
        src, dest = refs[inst, k, v], folder/f'{k}-{v}.wav'
        if field.sha(src) != row['source'] or field.sha(dest) != row['synth']:
            raise ValueError('Measurement inputs changed')
        real = previous.get(row['source'])
        if real is None:
            real = analyze(*field.read(src), k)
        synth = analyze(*field.read(dest), k)
        return dict(instrument=inst, key=k, velocity=v, source=row['source'], synth_sha=row['synth'],
                    real=real, synth=synth)
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, raw['rows']))
    summary = {}
    for inst in sorted(set(r['instrument'] for r in results)):
        notes = [r for r in results if r['instrument'] == inst]
        summary[inst] = summarize(notes)
    return dict(version=1, engine=raw['engine'], split=split, options=raw['options'],
                windows=WINDOWS, ranges=RANGES, summary=summary, rows=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--reference-cache', type=Path)
    args = parser.parse_args()
    data = report(args.folder, args.workers, args.reference_cache)
    with args.output.open('x', encoding='utf8') as stream:
        json.dump(data, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')
