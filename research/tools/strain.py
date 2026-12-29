"""Measure resolved partial sums in the middle register of grand.py tone pairs.

The statistic measures energy near predicted frequencies, not a source
separation. Room, neighbouring combinations and other modes may contribute.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt


def analyze(path, key, estimate):
    rate, pcm = wavfile.read(path)
    if (rate < 32000 or pcm.ndim != 2 or pcm.shape[1] != 2 or len(pcm) < rate * .85
            or not np.isfinite(pcm).all()):
        raise ValueError(f"Invalid stereo recording in {path}")
    x = sosfiltfilt(butter(3, 20, "highpass", fs=rate, output="sos"), pcm.astype(float), axis=0)
    peak = abs(x).max(axis=1)
    x = x[np.argmax(peak >= .12 * peak.max()):]
    if peak.max() < 1e-8 or len(x) < round(.85 * rate):
        raise ValueError(f"Missing or truncated tone in {path}")

    cents, stiffness = estimate["pitch"], estimate["B_micro"]
    if cents is None or stiffness is None or not -55 <= cents <= 55 or not 0 < stiffness < 5000:
        raise ValueError(f"Invalid partial fit for MIDI {key}")
    f0 = 440 * 2**((key - 69 + cents / 100) / 12)
    b = stiffness * 1e-6
    n = np.arange(1, 58)
    modes = f0 * n * np.sqrt((1 + b * n * n) / (1 + b))
    bands = {}
    for order in range(4, 38):
        lower = order // 2
        center = modes[lower - 1] + modes[order - lower - 1]
        radius = max(7., .0025 * center)
        # Keep distance even from the *edges* of the band. The stiff
        # transverse partial of the same order can be much louder.
        if 2250 <= center <= 5600 and abs(modes - center).min() > radius + max(12., .006 * center):
            bands[order] = (center, radius)

    def spectrum(start, stop):
        segment = x[round(rate * start):round(rate * stop)]
        windowed = segment * np.hanning(len(segment))[:, None]
        power = (abs(np.fft.rfft(windowed, rate, axis=0))**2).mean(axis=1)
        power /= max(1e-24, power[20:16000].sum())
        hz = np.arange(len(power))  # padded to one second
        return {j: power[abs(hz - center) < radius].sum() for j, (center, radius) in bands.items()}

    return {"early": spectrum(.05, .35), "late": spectrum(.38, .85)}


def measure(report, reference, tones):
    if report["layers"] != ["f=102"] or report["split"] not in ("dev", "holdout"):
        raise ValueError("Expected grand.py --split dev or holdout, layer f=102")
    keys = [k for k in range(44, 78) if (k % 3 == 1) == (report["split"] == "holdout")]
    rows = {r["key"]: r for r in report["recordings"]}
    if (len(rows) != len(report["recordings"]) or not set(keys) <= rows.keys()
            or any(rows[k]["velocity"] != 102 for k in keys)):
        raise ValueError("Missing, duplicated or mismatched middle-register notes")

    pairs, orders = {}, {}
    for k in keys:
        ref = analyze(reference / f"{k}-f.wav", k, rows[k]["ref"])
        synth = analyze(tones / f"{k}-102.wav", k, rows[k]["test"])
        common = sorted(ref["early"].keys() & synth["early"].keys())
        orders[k] = common
        subsets = {"all": common, "even": [j for j in common if not j % 2],
                   "odd": [j for j in common if j % 2], "near_first": [j for j in common if j in (13, 15)]}
        for name, indices in subsets.items():
            if not indices:
                continue
            for period in ref:
                def level(take):
                    return max(-75., 10 * np.log10(max(1e-24, sum(take[period][j] for j in indices))))
                pairs.setdefault(name + "_" + period, []).append((level(ref), level(synth)))
    if not pairs:
        raise ValueError("No resolved sums")

    metrics = {}
    for name, values in pairs.items():
        real, model = np.asarray(values).T
        diff = model - real
        metrics[name] = dict(keys=len(diff), mean_reference=round(float(real.mean()), 4),
                             mae=round(float(abs(diff).mean()), 4), bias=round(float(diff.mean()), 4))
    return dict(split=report["split"], plate=report["plate"], orders=orders, errors_db=metrics)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="grand.py JSON for the matching WAVs")
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--tones", type=Path, required=True, help="grand.py --keep directory")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = measure(json.loads(args.report.read_text(encoding="utf-8")), args.reference, args.tones)
    with args.out.open("x", encoding="utf-8") as dest:
        json.dump(result, dest, indent=2, allow_nan=False)
        dest.write("\n")
    print(" ".join(f"{name}={m['mae']}" for name, m in result["errors_db"].items()))
