"""R29. How much of a held note exceeds the end of its own recording?

Repeat diagnostics on B1 only. The final seconds may contain vibration and
damper movement. They are proxies, not measurements of a silent microphone.
This does not recompute or revise the original decisions.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import cohort_report as cr
import field_compare as fc
import field_study as fs

STAGES = ('attack', 'body', 'early', 'fall', 'late', 'tail', 'end')
ENDS = np.arange(-3600, -100, 500)
LOW = ((0, 100), (110, 260), (260, 410), (410, 610), (610, 1110), (1110, 1610))
MARGINS = (0, 6, 10, 15, 20)
MASKS = ('full', '40-160', '2-16k')
VERSION = 1


def slices(y, rate, onset, intervals):
    """Each time window followed by same-size views towards the end."""
    for a, b in intervals:
        n = round(b*rate/1000)-round(a*rate/1000)
        start = onset+round(a*rate/1000)
        starts = np.r_[start, len(y)+np.rint(ENDS*rate/1000).astype(int)]
        if (start < 0 or starts[-1]+n > len(y) or start+n > starts[1] or n < 128):
            raise ValueError('Overlapping or unavailable analysis windows')
        yield np.stack([y[i:i+n] for i in starts])


def features(frames, rate):
    """Full-band mean square, windowed 40–160 Hz and 2–16 kHz, ERB powers."""
    n = frames.shape[1]
    w, hz, erbs, _ = fs.bank(n, rate)
    spectrum = np.fft.rfft(frames.transpose(0, 2, 1)*w, axis=-1)
    # One-sided, average channels, no DC or Nyquist in any band.
    bins = np.sum(abs(spectrum)**2, axis=1)/(n*(w@w))
    erb = (erbs @ bins.T).T
    native = [np.mean(frames*frames, axis=(1, 2))]
    for lo, hi in ((40, 160), (2000, 16000)):
        native.append(bins[:, (hz >= lo) & (hz < hi)].sum(axis=1))
    return np.column_stack(native), erb


def proxy(p):
    """Power of the target and quartiles across seven end windows, in dB."""
    values = np.asarray(p)
    if len(values) != len(ENDS)+1 or not np.isfinite(values).all() or np.any(values < 0):
        raise ValueError('Expected finite non-negative powers')
    return fs.db(np.concatenate((values[:1], np.quantile(values[1:], [.25, .5, .75], axis=0))))


def read_verified(path, digest):
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'File changed {path.name}')
    rate, pcm = wavfile.read(BytesIO(data))
    if (pcm.ndim != 2 or pcm.shape[1] != 2 or not 32000 <= rate <= 192000
            or pcm.dtype.kind not in 'if' or not np.isfinite(pcm).all()):
        raise ValueError(f'Invalid stereo file {path.name}')
    return rate, pcm


def scaled(x):
    y = x.astype(float)
    return y/(2**(8*x.itemsize-1)) if x.dtype.kind == 'i' else y


def source_features(path, row):
    rate, pcm = read_verified(path, row['source'])
    n = len(pcm)
    if n < 9*rate:
        raise ValueError('Short record. No independent tail proxy available.')
    # Filter front and end separately with 0.4 s or more of guard on the inside.
    # The junction is never inside a measured window.
    x, onset, _ = fs.align(rate, scaled(pcm[:5*rate]))
    if abs(row['ref_onset']-onset) > 1e-8:
        raise ValueError('Source onset changed')
    tail = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), scaled(pcm[-4*rate:]), axis=0)
    y = np.concatenate((x, tail))
    coarse, narrow = [], []
    for frames in slices(y, rate, 0, fs.WINDOWS):
        native, erb = features(frames, rate)
        coarse.append(proxy(native))
        narrow.append(proxy(erb))
    low = [proxy(features(frames, rate)[0][:, 1]) for frames in slices(y, rate, 0, LOW)]
    coarse = np.stack(coarse)
    np.testing.assert_allclose(coarse[:, 0, 0]-row['ref_dbfs'], row['ref_db'], atol=6.e-6, rtol=0)
    return n/rate, coarse, np.stack(narrow), np.stack(low)


def rendering(path, row):
    rate, pcm = read_verified(path, row['synth'])
    x, onset, _ = fs.align(rate, scaled(pcm[:5*rate]))
    if abs(row['synth_onset']-onset) > 1e-8:
        raise ValueError('Candidate onset changed')
    data, erb = [], []
    for a, b in fs.WINDOWS:
        native, powers = features(x[None, round(a*rate/1000):round(b*rate/1000)], rate)
        data.append(native[0])
        erb.append(powers[0])
    data = fs.db(np.stack(data))
    np.testing.assert_allclose(data[:, 0]-data[1, 0], row['test_db'], atol=6.e-6, rtol=0)
    return data, fs.db(np.stack(erb))


def verified_inputs(folders):
    reports = [json.loads((folder/'field.json').read_bytes()) for folder in folders]
    if not reports or any(r['version'] != fs.VERSION or r['split'] != 'b1' or
                          r['windows_ms'] != [list(x) for x in fs.WINDOWS] or
                          r['bands_hz'] != fs.BANDS.tolist() or r['options'] for r in reports):
        raise ValueError('Only complete default B1 reports are allowed')
    indexes = [fc.index(report) for report in reports]
    specs = list(fs.entries('b1'))
    if any(len(table) != len(specs) for table in indexes):
        raise ValueError('Incomplete reports')
    for t in indexes[1:]:
        for key, first in indexes[0].items():
            if key not in t or any(first[k] != t[key][k] for k in fc.REFERENCE):
                raise ValueError('Recording or time changed')
    items = [(p, [t[group, k, v] for t in indexes]) for group, k, v, p, _ in specs]
    return [r['engine'] for r in reports], items


def extract(folders, jobs):
    engines, items = verified_inputs(folders)

    def pair(spec):
        p, rows = spec
        length, raw, bands, low = source_features(p, rows[0])
        pairs = [rendering(folder/p.name, row) for folder, row in zip(folders, rows, strict=True)]
        level, erbs = (np.stack(q) for q in zip(*pairs))
        return length, raw, bands, low, level, erbs

    with ThreadPoolExecutor(jobs) as pool:
        arrays = [np.stack(seq) for seq in zip(*pool.map(pair, items))]
    names = ('seconds', 'reference', 'ref_erb', 'low', 'model', 'model_erb')
    tags = np.array([(rows[0]['key'], rows[0]['velocity']) for _, rows in items])
    return dict(**dict(zip(names, arrays, strict=True)), version=VERSION, units=tags, engines=engines,
                reports=[fs.sha(f/'field.json') for f in folders],
                sources=cr.ordered([rows[0]['source'] for _, rows in items]))


def save(path, inputs, workers=2):
    result = extract(inputs, workers)
    with path.open('xb') as f:
        np.savez_compressed(f, **result)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    p.add_argument('reports', type=Path, nargs='+')
    p.add_argument('--workers', type=int, default=2, choices=(1, 2, 3, 4))
    args = p.parse_args()
    save(args.out, args.reports, args.workers)
