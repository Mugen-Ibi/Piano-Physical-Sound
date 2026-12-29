"""Audit bass radiation, sum frequencies and strike timing on the grand.py split."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt


def analyze(path, key, estimate):
    rate, pcm = wavfile.read(path)
    if pcm.ndim != 2 or pcm.shape[1] != 2 or pcm.dtype.kind not in "if" or not 32000 <= rate <= 192000:
        raise ValueError(f"Expected a stereo WAV in {path}")
    if len(pcm) < 1.8 * rate or not np.isfinite(pcm).all() or not np.any(pcm):
        raise ValueError(f"Invalid recording in {path}")
    x = sosfiltfilt(butter(3, 20, btype="highpass", fs=rate, output="sos"), pcm.astype(float), axis=0)
    peak = np.max(abs(x), axis=1)
    x = x[np.argmax(peak >= .12 * peak.max()):]
    if len(x) < 1.8 * rate or peak.max() < 1e-8:
        raise ValueError(f"Insufficient sustain in {path}")

    pitch, stiffness = estimate["pitch"], estimate["B_micro"]
    if pitch is None or stiffness is None or not -55 <= pitch <= 55 or not 0 < stiffness < 1000:
        raise ValueError(f"Invalid partial fit for MIDI {key}")
    f0 = 440 * 2**((key - 69 + pitch / 100) / 12)
    b = stiffness * 1e-6
    n = np.arange(1, 33)
    frequencies = f0 * n * np.sqrt((1 + b * n**2) / (1 + b))
    mixed = frequencies[12] + frequencies[14]
    separation = abs(frequencies - mixed).min()

    def segment(a, b):
        return x[round(a * rate):round(b * rate)]

    def level(a, b):
        return 10 * np.log10(np.mean(segment(a, b)**2) + 1e-24)

    edges = [0, .006, .012, .020, .040, .070, .120, .200]
    onset = np.array([level(a, b) for a, b in zip(edges, edges[1:])]) - level(.020, .200)

    def spectrum(a, b):
        y = segment(a, b)
        size = 2**int(np.ceil(np.log2(max(rate, len(y)))))
        p = (abs(np.fft.rfft(y * np.hanning(len(y))[:, None], size, axis=0))**2).mean(axis=1)
        return np.fft.rfftfreq(size, 1 / rate), p / max(p.sum(), 1e-24)

    def band(f, p, center, radius):
        return 10 * np.log10(max(1e-5, p[abs(f - center) < radius].sum()))

    feature = {"onset": onset}
    for name, start, end in (("early", .060, .860), ("late", .900, 1.800)):
        f, p = spectrum(start, end)
        # The wider window for higher transverse partials absorbs uncertainty
        # in extrapolating B above the fitted first 16 modes.
        z = np.array([band(f, p, h, .27 * f0) for h in frequencies])
        feature["partial_1_32_" + name] = z
        feature["partial_8_16_25_" + name] = z[[7, 15, 24]]
        feature["body_75_145_" + name] = band(f, p, 110, 35)
        # On A0 and nearby notes the predicted sum can coincide with H27.
        # Exclude overlap in BOTH waveforms from the paired statistics.
        if key >= 26 and separation > 10:
            feature["sum_band_" + name] = band(f, p, mixed, 5)
    return feature


def measure(report, reference, tones):
    if report["layers"] != ["f=102"] or report["split"] not in ("dev", "holdout"):
        raise ValueError("Expected grand.py --split dev or holdout, layer f=102")
    keys = [k for k in range(21, 45) if (k % 3 == 1) == (report["split"] == "holdout")]
    rows = {r["key"]: r for r in report["recordings"]}
    if (len(rows) != len(report["recordings"]) or not set(keys) <= rows.keys()
            or any(rows[k]["velocity"] != 102 for k in keys)):
        raise ValueError("Missing, duplicated or mismatched bass notes")
    pairs = {}
    for k in keys:
        ref = analyze(reference / f"{k}-f.wav", k, rows[k]["ref"])
        synth = analyze(tones / f"{k}-102.wav", k, rows[k]["test"])
        pairs[k] = {name: np.atleast_1d(synth[name] - ref[name]) for name in ref if name in synth}

    metrics = {}
    for name in sorted(set().union(*pairs.values())):
        values = np.vstack([row[name] for row in pairs.values() if name in row])
        metrics[name] = dict(keys=len(values), count=values.size, mae=round(float(abs(values).mean()), 4),
                             bias=round(float(values.mean()), 4))
    return dict(split=report["split"], plate=report["plate"], keys=keys, errors_db=metrics,
                sum_band_keys=[k for k, row in pairs.items() if "sum_band_early" in row])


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
