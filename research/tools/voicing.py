"""Measure the first two partials across the transition to short treble wires."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import acoustics


# Shorter blocks in the early part. Preserve notches instead of averaging
# the entire sustain into a single number dominated by its loudest part.
EDGES_MS = (30, 65, 105, 160, 230, 330, 500, 700, 850, 1000, 1250, 1500)
PHASES = {"early": slice(0, 3), "body": slice(3, 5), "ring": slice(5, 7), "late": slice(7, 11)}


def analyze(rate, samples, key):
    if (samples.ndim != 2 or samples.shape[1] != 2 or samples.dtype.kind not in "if"
            or not 32000 <= rate <= 192000 or len(samples) < 1.5 * rate):
        raise ValueError("Expected at least 1.5 seconds of stereo piano audio")
    x = samples.astype(float)
    if not np.isfinite(x).all():
        raise ValueError("Invalid samples")
    x = sosfiltfilt(butter(3, 20, "highpass", fs=rate, output="sos"), x, axis=0)
    peak = abs(x).max(axis=1)
    if peak.max() < 1e-12:
        raise ValueError("Silent note")
    x = x[np.argmax(peak >= .12 * peak.max()):]
    if len(x) < 1.5 * rate:
        raise ValueError("Insufficient sustain after onset")
    ref = np.mean(x[round(.02 * rate):round(.2 * rate)]**2)
    if ref < 1e-24:
        raise ValueError("No energy in reference window")
    f0 = 440 * 2**((key - 69) / 12)
    result = {name: [] for name in ("h1", "h2", "total")}
    for a, b in zip(EDGES_MS, EDGES_MS[1:]):
        clip = x[round(rate * a / 1000):round(rate * b / 1000)]
        window = np.hanning(len(clip))
        # Stereo power average. A wide band includes the whole beating
        # unison and accommodates tuning and second-partial stretch.
        bins = np.fft.rfftfreq(len(clip), 1 / rate)
        p = np.mean(abs(np.fft.rfft(clip * window[:, None], axis=0))**2, axis=1)
        # The DC bin and (for even lengths) the Nyquist bin have no mirror.
        p[1:(len(clip) + 1) // 2] *= 2
        p /= len(clip) * (window @ window) * ref
        for name, center in (("h1", f0), ("h2", 2 * f0), ("total", None)):
            power = p.sum() if center is None else p[abs(bins - center) < .21 * f0].sum()
            result[name].append(round(float(10 * np.log10(max(1e-5, power))), 4))
    return result


def summarize(rows):
    result = {}
    for band, keys in (("lower", range(70, 78)), ("upper", range(78, 89))):
        group = [row for row in rows if row["key"] in keys]
        if not group:
            raise ValueError("Missing voicing group")
        stats = {"n": len(group)}
        for measure in ("h1", "h2", "total"):
            diff = np.array([r["model"][measure] for r in group]) - np.array([r["ref"][measure] for r in group])
            for phase, span in {**PHASES, "all": slice(None)}.items():
                d = diff[:, span]
                stats[f"{measure}_{phase}"] = dict(mae=round(float(abs(d).mean()), 4),
                                                   bias=round(float(d.mean()), 4))
        result[band] = stats
    return dict(edges_ms=EDGES_MS, summary_db=result, notes=rows)


def measure(report, reference, tones):
    if report["layers"] != ["f=102"] or report["split"] not in ("dev", "holdout"):
        raise ValueError("Use grand.py with f=102 and a separate dev or holdout split")
    split = report["split"]
    rows = report["recordings"]
    keys = [k for k in range(70, 89) if (k % 3 == 1) == (split == "holdout")]
    if (len({r["key"] for r in rows}) != len(rows)
            or any((r["key"] % 3 == 1) != (split == "holdout") or r["velocity"] != 102 for r in rows)
            or not set(keys) <= {r["key"] for r in rows}):
        raise ValueError("Incomplete, duplicate or mixed note set")
    pairs = []
    for key in keys:
        real = analyze(*wavfile.read(reference / f"{key}-f.wav"), key)
        model = analyze(*wavfile.read(tones / f"{key}-102.wav"), key)
        pairs.append(dict(key=key, velocity=102, ref=real, model=model))
    return dict(split=split, plate=report["plate"], **summarize(pairs))


def iowa(exe):
    """Cross-instrument check using an existing local cache. No automatic downloads."""
    pairs = []
    with TemporaryDirectory() as tmp:
        for key, note in ((72, "C5"), (81, "A5"), (84, "C6")):
            for dynamic, velocity in acoustics.VELOCITIES.items():
                rate, x, digest = acoustics.iowa(note, dynamic, False)
                real = analyze(rate, x, key)
                name = f"{key}-{velocity}.wav"
                subprocess.run([str(exe.resolve()), "tone", str(key), str(velocity), "3", name],
                               cwd=tmp, check=True, stdout=subprocess.DEVNULL)
                model = analyze(*wavfile.read(Path(tmp) / name), key)
                pairs.append(dict(key=key, velocity=velocity, sha256=digest, ref=real, model=model))
    return summarize(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="grand.py report")
    parser.add_argument("--reference", type=Path, required=True, help="same reference folder as grand.py")
    parser.add_argument("--tones", type=Path, required=True, help="matching grand.py --keep folder")
    parser.add_argument("--iowa", type=Path, metavar="EXE", help="also check three cached Iowa notes at three velocities")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = measure(json.loads(args.report.read_text(encoding="utf-8")), args.reference, args.tones)
    if args.iowa:
        result["iowa"] = iowa(args.iowa)
    with args.out.open("x", encoding="utf-8") as dest:
        json.dump(result, dest, indent=2, allow_nan=False)
        dest.write("\n")
    for band, stats in result["summary_db"].items():
        print(band, *(f"{name}={stats[name]['mae']}" for name in ("h1_all", "h2_all", "total_all")))


if __name__ == "__main__":
    main()
