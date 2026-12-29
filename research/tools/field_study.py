"""Stereo time-frequency diagnostics. Analysis-only, never linked into Atelier.

All logarithmic levels are relative except level_dbfs and background_dbfs.
Keep one common gain within a note. Select bands from the reference alone.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.io import wavfile
from scipy.sparse import csr_matrix

import acoustics
import second_piano

ROOT = Path(__file__).resolve().parents[2]
# Rectangular RMS windows, Hann-weighted spectral windows (in milliseconds).
WINDOWS = [(0, 20), (20, 200), (220, 400), (400, 600), (850, 1050), (1350, 1550), (2100, 2450)]
BANDS = np.array([20, 125, 250, 500, 1000, 2000, 4000, 8000, 16000])
N_ERB = 40
VERSION = 1


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def entries(split):
    if split in ('dev', 'check'):
        for k in range(21, 109):
            if (k % 3 == 1) == (split == 'check'):
                yield 'Plath', k, 102, ROOT/f'build-grand/ref/plath/{k}-f.wav', None
        for suffix in ([''] if split == 'dev' else ['-validation', '-reserve', '-test', '-treble']):
            for r in acoustics.read_results('iowa'+suffix):
                if r['cents'] is not None and abs(r['cents']) <= 55:
                    name = f"Piano.{r['dynamic']}.{r['key']}.aiff.prefix"
                    yield 'Iowa', int(r['midi']), int(r['velocity']), acoustics.CACHE/name, r['sha256']
        if split == 'check':
            for r in acoustics.read_results('c5-reference'):
                layer = second_piano.LAYERS[r['dynamic']]
                yield ('C5', int(r['midi']), int(r['velocity']),
                       second_piano.CACHE/'reference'/f"{r['key']}v{layer}.flac", r['sha256'])
    elif split in ('b1', 'b2'):
        name, folder = (('BiVib', 'bivib') if split == 'b1' else ('BiVib upright', 'bivib-upright'))
        for k in range(21, 109):
            for v in range(12, 112, 11):
                yield name, k, v, ROOT/f'build-rd-ref/{folder}/open/{k}-{v}.wav', None
    else:
        raise ValueError(split)


def db(p):
    return 10*np.log10(np.maximum(p, 1.e-15))


def read(path, *, seconds=5):
    if path.suffix == '.prefix':
        return acoustics.decode_iowa(path.read_bytes())
    if path.suffix == '.flac':
        import soundfile as sf
        x, rate = sf.read(path, frames=seconds*48000)
        return rate, x
    rate, x = wavfile.read(path, mmap=False)
    x = x[:seconds*rate]
    if x.dtype.kind == 'i':
        return rate, x.astype(float) / 2**(8*x.itemsize-1)
    if x.dtype.kind == 'f':
        return rate, x.astype(float)
    raise ValueError(f'Expected a signed stereo file: {path}')


def align(rate, x):
    if (x.ndim != 2 or x.shape[1] != 2 or not np.isfinite(x).all()
            or not 32000 <= rate <= 192000):
        raise ValueError('Invalid stereo recording')
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), x, axis=0)
    peak = abs(x).max(axis=1)
    i = int(np.argmax(peak >= .12 * peak.max()))
    if peak.max() < 1e-8 or len(x)-i < rate*2.45:
        raise ValueError('Insufficient sustain or level')
    background = None
    if i >= .08*rate:
        background = float(db(np.mean(x[i-round(.08*rate):i-round(.02*rate)]**2)))
    return x[i:], i/rate, background


@lru_cache(maxsize=64)
def bank(n, rate):
    # Uniform spacing on the ERB-rate scale, triangular weights partition unity.
    hz = np.fft.rfftfreq(n, 1/rate)
    use = np.flatnonzero((hz >= BANDS[0]) & (hz < BANDS[-1]))
    erb = 21.4*np.log10(1 + .00437*hz[use])
    low, high = 21.4*np.log10(1 + .00437*BANDS[[0, -1]])
    u = np.clip((erb-low)*(N_ERB-1)/(high-low), 0, N_ERB-1)
    base = np.minimum(u.astype(int), N_ERB-2)
    bins = np.searchsorted(BANDS, hz[use], side='right')-1
    erbs = csr_matrix((np.r_[1-u+base, u-base], (np.r_[base, base+1], np.tile(use, 2))),
                      shape=(N_ERB, len(hz)))
    octaves = csr_matrix((np.ones(len(use)), (bins, use)), shape=(len(BANDS)-1, len(hz)))
    return np.hanning(n), hz, erbs, octaves


def frame(x, rate):
    w, hz, filters, octave = bank(len(x), rate)
    a, b = np.fft.rfft(x.T*w)
    lr = np.stack((abs(a)**2, abs(b)**2, (a*b.conj()).real, (a*b.conj()).imag), axis=1)
    band = octave @ lr
    stereo = lr[:, 0]+lr[:, 1]
    energy = filters @ stereo
    total = np.maximum(1e-30, energy.sum())
    # Only 20 Hz to 16 kHz contributes to the centroid.
    centroid = (filters @ (hz * stereo)).sum() / total
    return energy / total, band / total, centroid


def motion(rate, x):
    # 100 ms sliding power, 25 ms hop. Avoid frame-wise gain matching.
    n = round(.1*rate)
    start = np.rint(np.arange(0.10, .901, .025)*rate).astype(int)
    left, right = x[:start[-1]+n].T
    square = np.stack((left*left, right*right, ((left+right)*.5)**2), axis=1)
    integrals = np.vstack((np.zeros(3), np.cumsum(square, axis=0)))
    a, b, m = ((integrals[start+n] - integrals[start])/n).T
    power = db(.5*(a+b))
    t = np.linspace(-1, 1, len(start))
    trend = power.mean() + t*(t@power)/(t@t)
    return [np.std(power-trend), np.std(db(b)-db(a)), np.std(db(m)-power)]


def analyze(rate, raw):
    x, start, bg = align(rate, raw)
    levels, mid, field, fine, center = [], [], [], [], []
    for a, b in WINDOWS:
        y = x[round(a*rate/1000):round(b*rate/1000)]
        levels.append(db(np.mean(y*y)))
        mid.append(db(np.mean(y.mean(axis=1)**2)))
        erb, broad, f = frame(y, rate)
        fine.append(erb)
        field.append(broad)
        center.append(f)
    return dict(onset=start, background_dbfs=bg, level_dbfs=levels[1], envelope=np.array(levels)-levels[1],
                mono_loss=np.array(mid)-levels, center=np.array(center), motion=np.array(motion(rate, x)),
                field=np.array(field), fine=np.array(fine))


def compare(ref, test):
    """Return signed differences of descriptors and unsigned distances (names ending _mae)."""
    def spatial(x):
        # Sum channels as powers. Keep both in-phase and quadrature components.
        l, r, c, q = x['field'].transpose(2, 0, 1)
        total = l+r
        norm = np.sqrt(np.maximum(l*r, 1e-30))
        return dict(band=db(total), width=db(.5-c/np.maximum(total, 1e-30)),
                    balance=db(r)-db(l), coherence=c/norm, quadrature=q/norm)
    a, b = spatial(ref), spatial(test)
    out = dict(level=test['level_dbfs']-ref['level_dbfs'])
    for key, diff in zip(('beat', 'balance_motion', 'mono_motion'), test['motion']-ref['motion']):
        out[key] = diff
    use = (a['band'][1:5] >= -30)
    for key in a:
        out[key+'_mae'] = abs(b[key][1:5]-a[key][1:5])[use].mean()
    for j, name in enumerate(('attack', 'body', 'early', 'fall', 'late', 'tail', 'end')):
        if name != 'body':
            out[name] = test['envelope'][j]-ref['envelope'][j]
        # Symmetric log spectral distance with common relative floor.
        diff = np.maximum(-55., db(test['fine'][j]))-np.maximum(-55., db(ref['fine'][j]))
        out[name+'_erb_mae'] = np.mean(abs(diff))
        if j in (0, 1, 4):
            out[name+'_centroid_oct'] = np.log2(max(test['center'][j], 1)/max(ref['center'][j], 1))
            out[name+'_mono'] = test['mono_loss'][j]-ref['mono_loss'][j]
            out[name+'_high'] = db(test['field'][j, 5:, :2].sum())-db(ref['field'][j, 5:, :2].sum())
        if j in (1, 4):
            def low(t):
                return db(t['field'][j, :3, :2].sum())
            out[name+'_bass'] = low(test)-low(ref)
    if ref['background_dbfs'] is not None and ref['level_dbfs']+ref['envelope'][-1] >= ref['background_dbfs']+10:
        out['end_snr10'] = out['end']
    out['mean_erb_mae'] = np.mean([out[x+'_erb_mae'] for x in ('attack','body','early','fall','late')])
    return out


def summary(rows):
    metrics = defaultdict(list)
    for row in rows:
        for k, v in row['delta'].items():
            metrics[k].append(v)
    def aggregate(x):
        return dict(n=len(x), mae=round(float(np.mean(np.abs(x))), 5), bias=round(float(np.mean(x)), 5))
    return {k: aggregate(v) for k, v in metrics.items()}


def render(exe, where, key, vel, options=()):
    dest = where/f'{key}-{vel}.wav'
    subprocess.run([exe, 'tone', str(key), str(vel), '3', dest, *options], cwd=ROOT,
                   stdout=subprocess.DEVNULL, check=True)
    return dest


def run(exe, split, folder, workers, options=(), *, memory=None):
    if memory is not None:
        memory.check(exe, options)
    files = list(entries(split))
    folder = folder.resolve()
    if not folder.is_relative_to(ROOT):
        raise ValueError('Use a new output directory inside the project')
    folder.mkdir(parents=True, exist_ok=False)
    exe = exe.resolve(strict=True)
    keys = sorted({(k, v) for _, k, v, *_ in files})
    def one(pair):
        if memory is not None:
            digest, signal = memory.tone(*pair)
            return digest, analyze(memory.descriptor['rate'], signal)
        dest = render(exe, folder, *pair, options)
        return sha(dest), analyze(*read(dest))
    def reference(entry):
        name, k, v, path, expected = entry
        checksum = sha(path)
        if expected and expected != checksum:
            raise ValueError(f'Changed recording: {path}')
        test_hash, test = tones[k, v]
        ref = analyze(*read(path))
        return dict(instrument=name, key=k, velocity=v, source=checksum, synth=test_hash,
                    ref_onset=ref['onset'], synth_onset=test['onset'],
                    background_dbfs=ref['background_dbfs'], ref_dbfs=ref['level_dbfs'],
                    ref_db=[round(float(x), 5) for x in ref['envelope']],
                    test_db=[round(float(x), 5) for x in test['envelope']],
                    delta={k: round(float(x), 6) for k, x in compare(ref, test).items()})
    with ThreadPoolExecutor(workers) as pool:
        tones = dict(zip(keys, pool.map(one, keys), strict=True))
        rows = list(pool.map(reference, files))
    report = dict(version=VERSION, engine=sha(exe), split=split, options=options,
                  windows_ms=WINDOWS, bands_hz=BANDS.tolist(), count=len(rows), summary={}, rows=rows)
    if memory is not None:
        report['render'] = memory.descriptor
    for instrument in sorted({r['instrument'] for r in rows}):
        subset = [r for r in rows if r['instrument'] == instrument]
        report['summary'][instrument] = summary(subset)
        print(instrument, len(subset), ' '.join(f"{m}={v['mae']:.2f}({v['bias']:+.2f})"
              for m, v in report['summary'][instrument].items() if m in
              ['mean_erb_mae', 'beat', 'balance_motion', 'band_mae', 'width_mae',
               'balance_mae', 'body_high', 'body_centroid_oct', 'late', 'end', 'end_snr10']))
    (folder/'field.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n',
                                    encoding='utf-8')
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('exe', type=Path)
    p.add_argument('split', choices=('dev','check','b1','b2'))
    p.add_argument('folder', type=Path)
    p.add_argument('--workers', type=int, default=4, choices=range(1, 13))
    p.add_argument('--room', type=int)
    p.add_argument('--plate', type=int)
    args = p.parse_args()
    opts = []
    for opt in ('room', 'plate'):
        if getattr(args, opt) is not None:
            opts.extend(['--'+opt, str(getattr(args, opt))])
    run(args.exe, args.split, args.folder, args.workers, opts)
