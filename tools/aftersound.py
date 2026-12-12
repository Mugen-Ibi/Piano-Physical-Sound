"""Measure the time evolution of sustained middle-register tones kept by grand.py."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt


def db(power):
    return 10 * np.log10(power + 1e-28)


def analyze(path, note, estimate):
    rate, x = wavfile.read(path)
    if x.ndim != 2 or x.shape[1] != 2 or not (32000 <= rate <= 192000):
        raise ValueError(f"Expected stereo piano recording in {path}")
    x = sosfiltfilt(butter(3, 20, btype="highpass", fs=rate, output="sos"), x.astype(float), axis=0)
    peak = abs(x).max(axis=1)
    if not np.isfinite(peak).all() or peak.max() < 1e-9:
        raise ValueError(f"Empty or invalid waveform in {path}")
    start = np.argmax(peak >= .12 * peak.max())
    x = x[start:start + round(rate * 1.91)]
    if len(x) < 1.8 * rate:
        raise ValueError(f"Insufficient sustain in {path}")
    x = resample_poly(x, 24000, rate, axis=0)
    # Average stereo powers, avoiding phase cancellation on mono fold-down.
    frames = np.lib.stride_tricks.sliding_window_view(x, 1920, axis=0)[::480]
    power = (abs(np.fft.rfft(frames * np.hanning(1920), axis=-1)) ** 2).mean(axis=1)
    hz = np.fft.rfftfreq(1920, 1 / 24000)
    times = (np.arange(len(frames)) * 480 + 960) / 24000
    windows = {"early": (.04, .16), "middle": (.30, .65), "late": (.85, 1.50)}
    masks = {key: (times >= lo) & (times <= hi) for key, (lo, hi) in windows.items()}

    def band(lo, hi):
        return power[:, (hz >= lo) & (hz < hi)].sum(axis=1)

    total = band(30, 10000)
    base = total[masks["early"]].mean()
    pitch = estimate["pitch"]
    stiffness = estimate["B_micro"]
    if pitch is None or not -55 <= pitch <= 55 or stiffness is None or not 0 < stiffness < 10000:
        raise ValueError(f"Expected valid pitch and stiffness estimates for MIDI {note}")
    f0 = 440 * 2 ** ((note - 69 + pitch / 100) / 12)
    b = stiffness * 1e-6
    partials = []
    for n in range(1, 8):
        center = f0 * n * np.sqrt((1 + b * n * n) / (1 + b))
        radius = min(.4 * f0, max(24, .006 * center))
        partials.append(power[:, abs(hz - center) <= radius].sum(axis=1))

    def rebound(z):
        smooth = db(np.convolve(z, np.ones(6) / 6, "same")) - db(base)
        usable = np.maximum(-36, smooth[(times >= .22) & (times < 1.65)])
        return float(np.max(usable - np.minimum.accumulate(usable)))

    result = {"rebound": rebound(total), "fundamental_rebound": rebound(partials[0])}
    for when, mask in masks.items():
        local = db(total[mask].mean())
        if when != "early":
            result["level_" + when] = local - db(base)
        for name, z in (("high", band(2000, 6000)), ("fundamental", partials[0]),
                        ("second", partials[1]), ("third_to_seventh", np.sum(partials[2:], axis=0))):
            result[f"{name}_{when}"] = max(-40., db(z[mask].mean()) - local)
    return {k: round(float(v), 4) for k, v in result.items()}


def measure(report, reference, tones):
    if report["layers"] != ["f=102"] or report["split"] not in ("dev", "holdout"):
        raise ValueError("Use a separate grand.py --split dev or --split holdout report with f=102")
    keys = [n for n in range(55, 77) if (n % 3 == 1) == (report["split"] == "holdout")]
    rows = {row["key"]: row for row in report["recordings"]}
    if len(rows) != len(report["recordings"]) or not set(keys) <= rows.keys():
        raise ValueError("Report contains duplicate notes or lacks required middle-register notes")
    observed, simulated = {}, {}
    for n in keys:
        row = rows[n]
        if row["velocity"] != 102:
            raise ValueError(f"Expected velocity 102 for MIDI {n}")
        observed[n] = analyze(reference / f"{n}-f.wav", n, row["ref"])
        simulated[n] = analyze(tones / f"{n}-102.wav", n, row["test"])

    summary = {}
    for metric in observed[keys[0]]:
        x = np.array([observed[k][metric] for k in keys])
        y = np.array([simulated[k][metric] for k in keys])
        summary[metric] = dict(reference_median=round(float(np.median(x)), 4),
                               model_median=round(float(np.median(y)), 4),
                               mae=round(float(np.abs(x - y).mean()), 4))
    return dict(split=report["split"], plate=report["plate"], notes=keys, summary_db=summary,
                reference_db=observed, model_db=simulated)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="grand.py output JSON, default layer f=102")
    parser.add_argument("--tones", type=Path, required=True, help="matching grand.py --keep directory")
    parser.add_argument("--reference", type=Path, required=True, help="same recordings as grand.py")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = measure(json.loads(args.report.read_text(encoding="utf-8")), args.reference, args.tones)
    with args.out.open("x", encoding="utf-8") as dest:
        json.dump(result, dest, ensure_ascii=False, indent=2, allow_nan=False)
        dest.write("\n")
    print(" ".join(f"{k}={v['mae']}" for k, v in result["summary_db"].items()))


if __name__ == "__main__":
    main()
