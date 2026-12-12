"""Measure a build against the five published KTH notes and optional local stereo recordings."""
import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from acoustics import estimate_partials, spectrum

# Galembo & Askenfelt, STL-QPSR 1/1994, table 1, Steinway D.
KTH = {21: 160, 28: 67, 33: 59, 40: 70, 45: 95}
BANDS = {"bass": (21, 44), "middle": (45, 75), "top": (76, 108), "all": (21, 108)}


def db(power):
    return 10 * np.log10(power + 1e-20)


def features(wav, k):
    rate, s = wavfile.read(wav)
    if s.ndim != 2 or s.shape[1] != 2 or s.dtype.kind not in 'if':
        raise ValueError(f"expected stereo PCM in {wav}")
    s = s.astype(float) / (2**(s.itemsize*8-1) if s.dtype.kind == 'i' else 1)
    s = sosfiltfilt(butter(3, 20, btype='highpass', fs=rate, output='sos'), s, axis=0)
    if not np.isfinite(s).all() or abs(s).max() < 1e-7:
        raise ValueError(f"empty or non-finite {wav}")
    s = s[np.argmax(abs(s).max(axis=1) >= .12 * abs(s).max()):]
    if len(s) < 1.1 * rate:
        raise ValueError(f"insufficient sustain {wav}")
    nominal = 440 * 2 ** ((k-69)/12)
    pitch, b, count = estimate_partials(s, rate, nominal)
    def window(a, t):
        return s[round(rate*a):round(rate*t)]
    def rms(x):
        return db(np.mean(x*x))
    body = window(.02, .2)
    base = rms(body)
    f, p = spectrum(body, rate)
    mask = (f >= 20) & (f < 16000)
    f, p = f[mask], p[mask]
    p /= p.sum()
    def width(x):
        return rms((x[:, 0] - x[:, 1])/2) - rms(x)
    output = dict(pitch=1200*np.log2(pitch/nominal) if pitch else None, n=int(count), level=base,
                  B_micro=b*1e6 if b else None, centroid=np.log2(f@p), high=db(p[f >= 2000].sum()),
                  attack=rms(window(0, .02))-base, fall=rms(window(.4, .6))-base,
                  late=rms(window(.85, 1.05))-base, side=width(body), late_side=width(window(.4,.6)),
                  balance=rms(body[:, 1])-rms(body[:, 0]))
    if pitch:
        for i in range(1, 9):
            if not b and i > 1:
                break
            target = pitch*i*np.sqrt((1+(b or 0)*i*i)/(1+(b or 0)))
            if target < 15900:
                output[f'h{i}'] = db(p[abs(f-target) < max(10, target*.006)].sum())
    return output


def summary(rows):
    out = {}
    for band, (lo, hi) in BANDS.items():
        errors = {}
        for row in rows:
            k, a, b = row['key'], row['ref'], row['test']
            if not lo <= k <= hi or a["pitch"] is None or abs(a["pitch"]) > 55:
                continue
            if b["pitch"] is None:
                raise ValueError(f"model pitch missing for {k}")
            for feature, value in a.items():
                if feature == "n" or value is None or b.get(feature) is None:
                    continue
                partial = feature.startswith('h') and feature[1:].isdigit()
                if partial and value < -40:
                    continue
                error = b[feature] - value
                if feature == "B_micro":
                    error = np.log2(b[feature]/value)
                name = 'partial' if partial else 'B_oct' if feature == "B_micro" else feature
                errors.setdefault(name, []).append(error)
        # The microphones and the simulated output have no common absolute
        # calibration. Compare register-to-register shape after removing one
        # offset per dynamic layer, using the full selected set for every band.
        if "level" in errors:
            del errors["level"]
            for vel in sorted({r['velocity'] for r in rows}):
                usable = [r for r in rows if r['velocity'] == vel and r['ref']['pitch'] is not None
                          and abs(r['ref']['pitch']) <= 55]
                if not usable:
                    continue
                delta = [r['test']['level'] - r['ref']['level'] for r in usable]
                offset = np.median(delta)
                for r, d in zip(usable, delta, strict=True):
                    if lo <= r['key'] <= hi:
                        errors.setdefault('relative_level', []).append(d-offset)
        out[band] = {name: dict(n=len(x), mae=round(np.mean(np.abs(x)), 4),
                                bias=round(np.mean(x), 4)) for name, x in errors.items()}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('exe', type=Path)
    ap.add_argument('--reference', type=Path, help='stereo PCM <midi>-<layer>.wav')
    ap.add_argument('--layers', nargs='+', default=['f=102'])
    ap.add_argument('--plate', type=int, choices=range(101), metavar='PERCENT')
    ap.add_argument('--split', choices=['dev', 'holdout', 'all'], default='all')
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--keep', type=Path)
    args = ap.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(dir=Path.cwd()) as tmp:
        directory = args.keep or Path(tmp)
        directory.mkdir(exist_ok=True, parents=True)
        jobs = {(k, v) for k in KTH for v in (42, 76, 112)}
        refs = {}
        if args.reference:
            for layer in args.layers:
                label, vel = layer.split('=')
                for path in sorted(args.reference.glob(f'*-{label}.wav')):
                    key = int(path.stem.split('-')[0])
                    if args.split == 'all' or (key % 3 == 1) == (args.split == 'holdout'):
                        refs[key, int(vel)] = path
            if not refs:
                raise ValueError("no matching reference recordings")
        jobs = sorted(jobs | set(refs))
        def render(pair):
            k, v = pair
            dest = directory/f'{k}-{v}.wav'
            opts = [] if args.plate is None else ['--plate', str(args.plate)]
            subprocess.run([str(exe), "tone", str(k), str(v), "3", str(dest), *opts],
                           check=True, stdout=subprocess.DEVNULL)
            return features(dest, k)
        with ThreadPoolExecutor(4) as pool:
            tones = dict(zip(jobs, pool.map(render, jobs), strict=True))
            rows = [dict(key=k, velocity=v, ref=r, test=tones[k, v])
                    for (k, v), r in zip(refs, pool.map(lambda kv: features(refs[kv], kv[0]), refs), strict=True)]
    measured = []
    for k, target in KTH.items():
        values = [tones[k, v]["B_micro"] for v in (42, 76, 112)]
        measured.append(dict(key=k, target=target, B_micro=values, error_pct=[
            round(100*(x/target-1), 3) if x else None for x in values]))
    out = dict(split=args.split, layers=args.layers, plate=args.plate, KTH=measured,
               comparison=summary(rows), recordings=rows)
    with args.out.open("x", encoding="utf8") as dest:
        dest.write(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False)+'\n')
    for r in measured:
        print(r["key"], r["target"], r['error_pct'])
    for band, scores in out["comparison"].items():
        print(band, ' '.join(f"{name}={v['mae']:.3f}({v['bias']:+.2f})" for name, v in scores.items()))


if __name__ == '__main__':
    main()
