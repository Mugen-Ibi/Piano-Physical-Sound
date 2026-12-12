"""Compare short treble impacts and pitched decays using matching grand.py reports and WAVs."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def analyze(path, key):
    rate, x = wavfile.read(path)
    if x.ndim != 2 or x.shape[1] != 2 or not 32000 <= rate <= 192000 or x.dtype.kind not in "if":
        raise ValueError(f"Expected stereo recording in {path}")
    x = x.astype(float)
    if len(x) < 2 * rate or not np.isfinite(x).all():
        raise ValueError(f"Short or invalid recording in {path}")
    width = round(.001 * rate)
    p = np.mean(x[:len(x) // width * width].reshape(-1, width, 2)**2, axis=(1, 2))
    if p.max() < 1e-18:
        raise ValueError(f"Silent recording in {path}")
    x = x[width * np.argmax(p >= 10**(-2.5) * p.max()):]
    if len(x) < 2 * rate:
        raise ValueError(f"Insufficient sustain in {path}")

    def spectrum(a, b):
        y = x[round(a * rate):round(b * rate)]
        win = np.hanning(len(y))
        n = 2**int(np.ceil(np.log2(max(rate * .16, len(y)))))
        # Stereo power with window-energy normalization across unequal time bins.
        power = np.mean(abs(np.fft.rfft(y * win[:, None], n, axis=0))**2, axis=1)
        return np.fft.rfftfreq(n, 1 / rate), power * 2 / (n * np.sum(win**2))

    def db(z):
        return 10 * np.log10(max(z, 1e-24))

    f, p = spectrum(0, .1)
    nominal = 440 * 2**((key - 69) / 12)
    search = abs(f / nominal - 1) <= .035
    f0 = f[search][np.argmax(p[search])]
    baseline = db(p[abs(f - f0) < 40].sum())
    result = {}
    for name, a, b in (("body", .2, .6), ("ring", .6, .9), ("tail", 1.6, 2.0)):
        f, p = spectrum(a, b)
        result["fundamental_" + name] = db(p[abs(f - f0) < 40].sum()) - baseline

    if key >= 89:
        for name, a, b in (("attack", 0, .025), ("sustain", .06, .12)):
            f, p = spectrum(a, b)
            total = db(p.sum())
            # Keep this band below F1. Do not score a bright second partial
            # or a slightly displaced F1 as broadband mechanical impact.
            result["knock_" + name] = db(p[(f >= 810) & (f < 1120)].sum()) - total
            mask = (f >= 1800) & (f < 5000)
            for n in range(1, 5):
                mode = n * f0
                stretch = min(.065, .008 * (n*n - 1))
                mask &= (f < mode - 250) | (f > mode * (1 + stretch) + 250)
            result["off_partial_" + name] = db(p[mask].sum()) - total
            result["second_" + name] = db(p[(f >= 2*f0 - 90) & (f <= 2.08*f0 + 90)].sum()) - total
    return {k: round(float(v), 4) for k, v in result.items()}


def measure(report, reference, tones):
    if report["layers"] != ["f=102"] or report["split"] not in ("dev", "holdout"):
        raise ValueError("Expected grand.py --split dev or holdout with f=102")
    keys = [k for k in range(76, 109) if (k % 3 == 1) == (report["split"] == "holdout")]
    rows = {row["key"]: row for row in report["recordings"]}
    if (len(rows) != len(report["recordings"]) or not set(keys) <= rows.keys()
            or any(rows[k]["velocity"] != 102 for k in keys)):
        raise ValueError("Report lacks an unambiguous set of treble notes at velocity 102")
    real = {k: analyze(reference / f"{k}-f.wav", k) for k in keys}
    model = {k: analyze(tones / f"{k}-102.wav", k) for k in keys}
    stats = {}
    for metric in real[keys[-1]]:
        notes = [k for k in keys if metric in real[k]]
        x = np.array([real[k][metric] for k in notes])
        y = np.array([model[k][metric] for k in notes])
        stats[metric] = dict(n=len(notes), reference_median=round(float(np.median(x)), 4),
                             model_median=round(float(np.median(y)), 4),
                             mae=round(float(abs(x - y).mean()), 4))
    return dict(split=report["split"], plate=report["plate"], notes=keys, summary_db=stats,
                reference_db=real, model_db=model)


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
