"""R08 bass study on local development recordings only. Never fetch audio."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from acoustics import ROOT, collection, estimate_partials, iowa


WINDOWS = {"attack": (0, .020), "body": (.020, .200), "early": (.060, .860), "late": (.900, 1.800)}
THIRDS = 25 * 2 ** (np.arange(28) / 3)
ORDERS = np.arange(1, 33)
NODES = np.array([8, 16, 25])


def db(p):
    return 10 * np.log10(np.maximum(1.e-15, p))


def measure(rate, pcm, key, margins=None):
    if (pcm.ndim != 2 or pcm.shape[1] != 2 or len(pcm) < 1.8 * rate or not 32000 <= rate <= 192000
            or not np.isfinite(pcm).all() or pcm.dtype.kind not in "if"):
        raise ValueError("Need finite stereo audio at 32-192 kHz")
    y = sosfiltfilt(butter(3, 20, "highpass", fs=rate, output="sos"), pcm.astype(float), axis=0)
    mag = abs(y).max(axis=1)
    start = int(np.argmax(mag >= .12 * mag.max()))
    if margins is not None and start >= round(.100 * rate):
        # Compare band power on the reference only, before measuring relative spectra.
        upper = min(16000., .49 * rate)
        z = sosfiltfilt(butter(4, [2000, upper], "bandpass", fs=rate, output="sos"), y, axis=0)
        noise = db(np.mean(z[start-round(.100*rate):start-round(.030*rate)]**2))
        for label, (a, end) in WINDOWS.items():
            segment = z[start+round(a*rate):start+round(end*rate)]
            margins[label] = float(db(np.mean(segment**2)) - noise)
    y = y[start:]
    if mag.max() < 1.e-8 or len(y) < 1.8 * rate:
        raise ValueError("Silent or too short after onset")
    nominal = 440 * 2**((key - 69) / 12)
    f, b, count = estimate_partials(y, rate, nominal)
    if not f or not b or count < 3:
        raise ValueError(f"Missing partial fit for {key}")
    cents = 1200 * np.log2(f / nominal)
    freq = f * ORDERS * np.sqrt((1 + b * ORDERS**2) / (1 + b))

    def section(a, z):
        return y[round(rate*a):round(rate*z)]

    def rms(a, z):
        return db(np.mean(section(a, z)**2))

    base = rms(*WINDOWS["body"])
    edges = [0, .006, .012, .020, .040, .070, .120, .200]
    row = dict(onset=np.array([rms(a, z) - base for a, z in zip(edges, edges[1:])]))
    for name, (a, z) in WINDOWS.items():
        x = section(a, z)
        nfft = 2**int(np.ceil(np.log2(max(rate / 4, len(x)))))
        p = np.mean(abs(np.fft.rfft(x * np.hanning(len(x))[:, None], nfft, axis=0))**2, axis=1)
        h = np.fft.rfftfreq(nfft, 1 / rate)
        p[(h < 20) | (h > 16000)] = 0
        p /= p.sum()
        cdf = np.r_[0, p.cumsum()]

        def below(hz):
            return cdf[np.searchsorted(h, hz)]

        row[name + "_centroid_oct"] = np.log2(h @ p)
        row[name + "_high"] = db(p[h >= 2000].sum())
        row[name + "_1160_2320"] = db(below(2320) - below(1160))
        row[name + "_thirds"] = db(np.diff(below(THIRDS))).clip(-50)
        if name in ("early", "late"):
            row[name + "_level"] = rms(a, z) - base
            partials = db(below(freq + .27*f) - below(freq - .27*f)).clip(-50)
            row[name + "_partial"] = partials
            row[name + "_low8"] = partials[:8]
            row[name + "_nodes"] = partials[NODES - 1]
            row[name + "_other"] = partials[~np.isin(ORDERS, NODES)]
    row["partial_change"] = row["late_partial"] - row["early_partial"]
    row["third_change"] = row["late_thirds"] - row["early_thirds"]
    row["centroid_change_oct"] = row["late_centroid_oct"] - row["early_centroid_oct"]
    return float(cents), row


def summarize(pairs):
    if not pairs:
        raise ValueError("Empty group")
    result = {}
    for metric in pairs[0][0]:
        delta = np.stack([np.atleast_1d(s[metric] - r[metric]) for r, s in pairs])
        result[metric] = [round(float(x), 5) for x in (abs(delta).mean(), delta.mean())]
    return result


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def study(executables, plath):
    samples = [(k, 102, None, None) for k in range(21, 59) if k % 3 != 1]
    samples.extend((k, v, name, level) for k, name, level, v in collection() if k <= 58)
    refs, hashes, excluded, margins = {}, {}, {}, {}

    def reference(sample):
        k, v, name, level = sample
        if name is None:
            path = plath / f"{k}-f.wav"
            r, y = wavfile.read(path)
            sha = digest(path)
        else:
            r, y, sha = iowa(name, level, False)
        margin = {}
        cents, row = measure(r, y, k, margin)
        return k, v, cents, row, sha, margin

    result = dict(inputs=hashes, excluded_cents=excluded, values=["mae", "bias_synth_minus_reference"],
                  band_edges_hz=THIRDS.round(6).tolist(), windows_s=WINDOWS, builds={})
    with ThreadPoolExecutor(3) as pool, tempfile.TemporaryDirectory(dir=Path.cwd()) as temp:
        for k, v, cents, row, sha, margin in pool.map(reference, samples):
            hashes[f"{k}-{v}"] = sha
            if abs(cents) > 55:
                excluded[f"{k}-{v}"] = round(cents, 3)
            else:
                refs[k, v] = row
                margins[k, v] = margin
        for name, exe in executables.items():
            directory = Path(temp) / str(len(result["builds"]))
            directory.mkdir()

            def render(item):
                k, v = item
                path = directory / f"{k}-{v}.wav"
                subprocess.run([str(exe.resolve(strict=True)), "tone", str(k), str(v), "3", str(path)],
                               stdout=subprocess.DEVNULL, check=True)
                cents, row = measure(*wavfile.read(path), k)
                if abs(cents) > 55:
                    raise ValueError(f"Pitch outside test range in {path}")
                return row

            outputs = dict(zip(refs, pool.map(render, refs), strict=True))
            build = dict(sha256=digest(exe), groups={})
            for dataset in ("Plath", "Iowa"):
                for group, lo, hi in (("all", 21, 58), ("bass", 21, 36), ("transition", 37, 58)):
                    cases = [(k, v) for k, v in refs if lo <= k <= hi and (v == 102) == (dataset == "Plath")]
                    pairs = [(refs[item], outputs[item]) for item in cases]
                    build["groups"][dataset + "_" + group] = dict(notes=len(cases), metrics=summarize(pairs))
            for velocity in (32, 76, 116):
                pairs = [(refs[item], outputs[item]) for item in refs if item[1] == velocity]
                build["groups"][f"Iowa_{velocity}"] = dict(notes=len(pairs), metrics=summarize(pairs))
            keys = [k for k, v in refs if v == 32 and (k, 116) in refs]
            def contrast(rows, k):
                return {metric: rows[k, 116][metric] - rows[k, 32][metric] for metric in rows[k, 32]}
            pairs = [(contrast(refs, k), contrast(outputs, k)) for k in keys]
            build["groups"]["Iowa_ff_minus_pp"] = dict(notes=len(keys), metrics=summarize(pairs))
            build["iowa_high_margin_10dB"] = {}
            for label in WINDOWS:
                valid = [(k, v) for k, v in refs if v != 102 and margins[k, v].get(label, -np.inf) >= 10]
                keys = [k for k, v in valid if v == 32 and (k, 116) in valid]
                metric = label + "_high"
                selected = {}
                for tag, group in (("all", valid), ("pp", [i for i in valid if i[1] == 32])):
                    pairs = [(refs[i], outputs[i]) for i in group]
                    selected[tag] = [len(pairs), summarize(pairs)[metric] if pairs else None]
                pairs = [(contrast(refs, k), contrast(outputs, k)) for k in keys]
                selected["ff_minus_pp"] = [len(pairs), summarize(pairs)[metric] if pairs else None]
                build["iowa_high_margin_10dB"][label] = selected
            result["builds"][name] = build
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="append", nargs=2, metavar=("NAME", "EXE"), required=True)
    parser.add_argument("--plath", type=Path, default=ROOT / "build-grand/ref/plath")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    paths = {name: Path(path) for name, path in args.build}
    if len(paths) != len(args.build):
        parser.error("Build names must be unique")
    report = study(paths, args.plath)
    with args.out.open("x", encoding="utf-8") as dest:
        json.dump(report, dest, allow_nan=False, indent=2)
        dest.write("\n")
