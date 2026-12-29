"""Pressure below the fundamental of the permanently open treble courses.

Data from the paired field_study and maps_study manifests. One fixed reference
level per strike. Do not time-shift individual windows or normalize each band.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.fft import next_fast_len

import field_study as fs
import maps_study as ms

TIMES = ((0, 35), (35, 80), (80, 160), (160, 300), (300, 500), (500, 650),
         (850, 1050), (1350, 1550), (2100, 2450))
EDGES = ('bass', 'frame', 'action', 'below', 'wire', 'air', 'full')
CLASSES = ('all', 'clean', 'unknown')


def bands(samples, rate, key):
    """Mean stereo pressure squared, one-sided spectrum, Hann RMS correction."""
    if (samples.ndim != 2 or samples.shape[1] != 2 or len(samples) < .03*rate
            or not 89 <= key <= 108 or not 32000 <= rate <= 192000):
        raise ValueError('Invalid treble probe')
    weight = np.hanning(len(samples))
    size = next_fast_len(2*len(samples))
    hz = np.fft.rfftfreq(size, 1/rate)
    power = np.sum(abs(np.fft.rfft(samples*weight[:, None], n=size, axis=0))**2, axis=1)
    power /= size*(weight@weight)
    f = 440.*2**((key-69)/12)
    limits = [(40., 160.), (160., 350.), (350., 1100.), (140., .85*f),
              (.90*f, 1.10*f), (1.2*f, 16000.), (40., 16000.)]
    return np.array([power[(hz >= lo) & (hz < hi)].sum() for lo, hi in limits])


def measure(rate, raw, onset, key, times, maps=False):
    if not np.isfinite(raw).all() or not np.isfinite(onset):
        raise ValueError('Invalid onset or waveform')
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)

    def window(a, b):
        return ms.slices(rate, x, onset+a/1000, onset+b/1000)
    level = np.mean(window(20, 160)**2)
    if level < 1.e-15:
        raise ValueError('Silent interval')
    power = np.stack([bands(window(a, b), rate, key) for a, b in times])
    noise = None
    if maps:
        noise = bands(ms.slices(rate, x, .110, .320), rate, key)
    elif onset >= .08:
        noise = bands(window(-80, -20), rate, key)
    return np.maximum(-100., fs.db(power/level)), None if noise is None else fs.db(noise/level)


def metrics(ref, synth, noise, flags):
    if ref.shape != synth.shape or not np.isfinite(ref).all() or not np.isfinite(synth).all():
        raise ValueError('Missing values')
    clean = np.zeros_like(ref, dtype=bool)
    if noise is not None and not flags:
        clean = (ref >= noise[None, :]+10.) & (ref >= -55.)
    return dict(reference=ref.round(4).tolist(), test=synth.round(4).tolist(),
                noise=None if noise is None else noise.round(4).tolist(), valid=clean.tolist())


def quantify(items, mask):
    if mask not in CLASSES:
        raise ValueError('Unknown mask')
    stats = {}
    for col, key in enumerate(EDGES):
        by_time = {}
        for j, (a, b) in enumerate(TIMES):
            pairs = []
            for row in items:
                if j >= len(row['valid']):
                    continue
                if mask == 'clean' and not row['valid'][j][col]:
                    continue
                if mask == 'unknown' and (row['noise'] is not None or row['flags']):
                    continue
                pairs.append((row['reference'][j][col], row['test'][j][col]))
            if not pairs:
                continue
            v = np.array(pairs)
            err = v[:, 1]-v[:, 0]
            by_time[str(a)] = dict(n=len(v), mean=np.mean(v, axis=0).round(4).tolist(),
                                   mae=round(float(np.mean(abs(err))), 4),
                                   bias=round(float(np.mean(err)), 4),
                                   q=np.percentile(err, [25, 50, 75]).round(4).tolist())
        stats[key] = by_time
    return stats


def analyze(folder, mfolder, workers=2):
    raw = json.loads((folder/'field.json').read_bytes())
    split = raw['split']
    if raw['version'] != 1 or split not in ('dev', 'check', 'b1'):
        raise ValueError('Expected known development or repeat set')
    inputs = []
    for r, (instrument, key, velocity, path, expected) in zip(raw['rows'], fs.entries(split), strict=True):
        if (instrument, key, velocity) != (r['instrument'], r['key'], r['velocity']):
            raise ValueError('Input order changed')
        if key < 89:
            continue
        if expected and r['source'] != expected:
            raise ValueError('Reference mismatch')
        inputs.append((dict(source=instrument, key=key, velocity=velocity, flags=[], pedal=False, style='field',
                            real=r['source'], synth=r['synth'], start=[r['ref_onset'], r['synth_onset']]),
                       path, folder/f'{key}-{velocity}.wav'))
    if mfolder is not None:
        item = json.loads((mfolder/'results.json').read_bytes())
        if (item['split'] != split or item['engine'] != raw['engine'] or item['version'] != 1
                or item['options'] != raw['options']):
            raise ValueError('Different instrument, split or settings')
        groups = {p.id: p for p in ms.inventory(['key']) if p.split == split and p.notes[0][2] >= 89}
        seen = set()
        for r in item['rows']:
            if r['id'] not in groups:
                continue
            p = groups[r['id']]
            if p.id in seen or p.hashes['wav'] != r['real'] or p.hashes['mid'] != r['midi']:
                raise ValueError('MAPS input changed')
            seen.add(p.id)
            starts = [p.notes[0][0]+t/1000 for t in r['offsets_ms']]
            inputs.append((dict(source='MAPS', key=p.notes[0][2], velocity=p.notes[0][3], flags=r['flags'],
                                pedal=p.pressed, style=p.style, real=r['real'], synth=r['synth'], start=starts),
                           ms.maps.ROOT/p.group/(p.id+'.wav'), mfolder/(p.id+'.wav')))
        if seen != set(groups):
            raise ValueError('Incomplete MAPS keyboard group')

    def read(o):
        spec, a, b = o
        if fs.sha(a) != spec['real'] or fs.sha(b) != spec['synth']:
            raise ValueError('Waveform checksum mismatch')
        is_maps = spec['source'] == 'MAPS'
        count = 6 if is_maps else len(TIMES)
        def collect(i, path):
            return measure(*fs.read(path), spec['start'][i], spec['key'], TIMES[:count], is_maps)
        ref, noise = collect(0, a)
        test, _ = collect(1, b)
        return dict(**spec, **metrics(ref, test, noise, spec['flags']))

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(read, inputs))
    return dict(version=1, split=split, engine=raw['engine'], options=raw['options'], times=TIMES,
                bands=EDGES, rows=rows)


def summarize(rows, criterion='clean'):
    out = {}
    for group in sorted(set(row['source'] for row in rows)):
        items = [row for row in rows if row['source'] == group]
        out[group] = quantify(items, criterion)
        if group == 'MAPS':
            for p in (False, True):
                out['MAPS-pedal'+str(int(p))] = quantify([r for r in items if r['pedal'] == p], criterion)
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--maps', type=Path)
    parser.add_argument('--workers', type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    result = analyze(args.folder, args.maps, args.workers)
    with args.out.open('x', encoding='utf8') as f:
        json.dump(result, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')
    for group in ('clean', 'unknown'):
        for name, sub in summarize(result['rows'], group).items():
            for k in ('below', 'wire'):
                values = sub[k]
                if values:
                    print(name, group, k, ' '.join(f"{a}={b['bias']:+.2f}({b['n']})" for a, b in values.items()))
