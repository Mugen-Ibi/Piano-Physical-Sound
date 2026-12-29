"""Band levels and time below threshold for matched MAPS dev note diagnostics.

Supply the results.json of an existing complete dev run to select records.
The folder holds one same-name synthetic WAV per record, or use --render from the project root.
Only reference data determine eligibility. No archive inventory or networking.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

import field_study as fs
import maps_study as ms

DEV_HASH = '3c8b12052e6225783b9409ed50a3c1279a900cd0c2b02767872ce47ee9dc24ab'
WINDOWS = ((-120, 0), (0, 100), (100, 200), (200, 300), (100, 300),
           (300, 450), (450, 600), (600, 750))
BANDS = ((40, 300), (300, 1800), (1800, 4000), (4000, 10000))


def performances(manifest):
    if manifest['split'] != 'dev' or len(manifest['rows']) != 402:
        raise ValueError('Expected the complete MAPS development split')
    sources = [(r['id'], r.get('midi'), r.get('real')) for r in manifest['rows']]
    if sha256(json.dumps(sources, separators=(',', ':')).encode()).hexdigest() != DEV_HASH:
        raise ValueError('Unrecognized development source list')
    seen = set()
    for row in manifest['rows']:
        name = row['id']
        group = 'random' if row['style'].startswith('P') else 'key'
        pattern = ms.maps.KEY if group == 'key' else ms.maps.CHORD
        if name in seen or ms.partition(row['keys']) != 'dev' or not pattern.fullmatch(name+'.mid'):
            raise ValueError('Duplicate, malformed or non-development record')
        seen.add(name)
        source = ms.maps.ROOT/group/(name+'.mid')
        if fs.sha(source) != row['midi']:
            raise ValueError('MIDI checksum')
        notes, pedal = ms.parse(source.read_bytes())
        if [n[2] for n in notes] != row['keys']:
            raise ValueError('Unexpected MIDI notes')
        yield ms.Performance(group, name, row['style'], 'dev', notes, pedal,
                             dict(mid=row['midi'], wav=row['real']))


def crossing(signal, rate, first):
    """First 50 ms with every 10 ms block at least 20 dB below initial power."""
    if rate % 100 or len(signal) != rate * 9 // 10:
        raise ValueError('Expected 900 ms divisible into 90 equal frames')
    relative = (signal.reshape(90, -1)**2).mean(axis=1)/first
    return next((10*i for i in range(86) if max(relative[i:i+5]) < .01), 850)


def bands(x, rate, pitch):
    """Two-channel average power, Hann window, optionally near nominal f0."""
    n = len(x)
    hz = np.fft.rfftfreq(n, 1/rate)
    w = np.hanning(n)
    left, right = np.fft.rfft(x.T*w)
    power = (abs(left)**2 + abs(right)**2)/(n*np.sum(w*w))
    parts = [power[(hz >= lo) & (hz < hi)].sum() for lo, hi in BANDS]
    if pitch is not None:
        parts.append(power[abs(hz-pitch) <= max(2*rate/n, .035*pitch)].sum())
    return np.array(parts)


def diagnostics(path, perf, offset):
    if perf.split != 'dev':
        raise ValueError('Development measurements only')
    rate, raw = fs.read(path, seconds=9)
    audio = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)

    def block(a, b):
        return ms.slices(rate, audio, a, b)

    start = perf.notes[0][0] + offset
    first = ms.power(block(start+.02, start+.16))
    at = perf.stop + offset
    pitch = 440*2**((perf.notes[0][2]-69)/12) if perf.group == 'key' else None
    bg = bands(block(.11, .32), rate, pitch)/first
    result = dict(bg=fs.db(bg).tolist(), band=[], level=[], width=[])
    for a, b in WINDOWS:
        x = block(at+a/1000, at+b/1000)
        result['band'].append(fs.db(bands(x, rate, pitch)/first).tolist())
        level = ms.power(x)
        result['level'].append(float(fs.db(level/first)))
        result['width'].append(float(fs.db(ms.power(.5*(x[:, 0]-x[:, 1]))/max(level, 1e-16))))
    result['t20'] = crossing(block(at, at+.9), rate, first)
    return result


def groups(rows):
    result = defaultdict(list)
    for row in rows:
        name = 'chord' if row['style'].startswith('P') else row['style']
        result[name].append(row)
        result[name+('-down' if row['pedal'] else '-up')].append(row)
        if not row['flags']:
            result[name+'-ok'].append(row)
        if name != 'chord':
            k = row['keys'][0]
            result[name+('-lo' if k < 45 else '-mid' if k < 85 else '-hi')].append(row)
            if k != 66:
                result[name+'-without66'].append(row)
    return result


def stats(group, w=4, b=1, gate=True):
    observed, predicted = [], []
    for row in group:
        def get(k):
            return row[k]['band'][w][b] if b is not None else row[k]['level'][w]
        ref, test = get('ref'), get('test')
        bg = row['ref']['bg'][b] if b is not None else row['noise']
        if not gate or ref >= bg+10:
            observed.append(ref)
            predicted.append(test)
    if not observed:
        return dict(n=0)
    delta = np.subtract(predicted, observed)
    return dict(n=len(observed), mae=round(abs(delta).mean(), 4), bias=round(delta.mean(), 4),
                obs=round(np.mean(observed), 4), test=round(np.mean(predicted), 4),
                overshoot=round(np.maximum(delta, 0).mean(), 4), under=round(np.maximum(-delta, 0).mean(), 4),
                p90_abs=round(np.percentile(abs(delta), 90), 4))


def times(group):
    eligible = [r for r in group if r['noise'] <= -30]
    if not eligible:
        return dict(n=0)
    x = np.array([r['ref']['t20'] for r in eligible])
    y = np.array([r['test']['t20'] for r in eligible])
    return dict(n=len(x), mae=round(abs(x-y).mean(), 2), bias=round((y-x).mean(), 2),
                ref_censored=int((x == 850).sum()), test_censored=int((y == 850).sum()))


def describe(rows):
    result = {}
    for key, records in groups(rows).items():
        result[key] = dict(count=len(records), time_ms=times(records), mid=stats(records),
                           mid_all=stats(records, gate=False), level=stats(records, b=None))
        if not key.startswith('chord'):
            result[key]['fundamental'] = stats(records, b=4)
        if key in ('NO', 'ST', 'RE', 'chord'):
            result[key]['windows'] = [[stats(records, w, b) for b in range(len(BANDS))]
                                      for w in range(len(WINDOWS))]
    return result


def measure(manifest, folder, jobs, exe=None):
    controls = list(performances(manifest))
    if exe is not None:
        exe = exe.resolve(strict=True)
        digest = fs.sha(exe)
        folder = folder.resolve()
        if not folder.is_relative_to(fs.ROOT):
            raise ValueError('Use a new folder in the project')
        folder.mkdir(parents=True, exist_ok=False)

    def one(perf):
        ref = ms.maps.ROOT/perf.group/(perf.id+'.wav')
        test = folder/(perf.id+'.wav')
        if fs.sha(ref) != perf.hashes['wav']:
            raise ValueError('Reference checksum')
        if exe is not None:
            ms.render(perf, exe, folder, ())
        x, y = ms.analyze(ref, perf), ms.analyze(test, perf)
        row = ms.compare(perf, x, y)
        row.update(ref=diagnostics(ref, perf, x['offset']), test=diagnostics(test, perf, y['offset']),
                   synth=fs.sha(test))
        return row

    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(one, controls))
    if exe is not None and digest != fs.sha(exe):
        raise ValueError('Engine changed during rendering')
    return dict(windows_ms=WINDOWS, bands_hz=BANDS, summary=ms.summary(rows), release=describe(rows),
                engine=digest if exe is not None else None, rows=rows)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('manifest', type=Path)
    p.add_argument('folder', type=Path)
    p.add_argument('output', type=Path)
    p.add_argument('--workers', type=int, choices=(1, 2, 3), default=2)
    p.add_argument('--render', type=Path, metavar='EXE', help='Render the known dev set to a fresh folder')
    args = p.parse_args()
    if args.output.exists():
        p.error('Choose a new output path')
    data = measure(json.loads(args.manifest.read_text(encoding='utf8')), args.folder, args.workers, args.render)
    with args.output.open('x', encoding='utf8') as fp:
        json.dump(data, fp, allow_nan=False, separators=(',', ':'))
        fp.write('\n')
