"""Inspect the isolated stereo room response, before the piano pickup."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import butter, sosfilt


def statistics(x, rate):
    energy = (x * x).sum(axis=1)
    curve = np.cumsum(energy[::-1])[::-1]
    if not np.isfinite(curve[0]) or curve[0] <= 0:
        raise ValueError("Invalid room response")
    # Stereo reverse integration, −5 to −35 dB linear fit.
    falling = 10 * np.log10(np.maximum(curve / curve[0], 1.e-24))
    a, b = np.searchsorted(-falling, [5., 35.])
    if b - a < 8 or b == len(x):
        raise ValueError("Insufficient decay range")
    t = np.arange(b - a) / rate
    slope, intercept = np.polyfit(t, falling[a:b], 1)
    if slope >= 0:
        raise ValueError("Non-decaying response")
    rmse = np.sqrt(np.mean((falling[a:b] - (slope * t + intercept))**2))
    return {"t30_s": round(float(-60 / slope), 4),
            "fit_rmse_db": round(float(rmse), 4),
            "energy_db": round(float(10 * np.log10(.5 * curve[0])), 4)}


def measure(exe, rate, percent):
    raw = subprocess.run([exe, "--impulse", str(rate), str(percent)],
                         stdout=subprocess.PIPE, check=True).stdout
    x = np.frombuffer(raw, dtype="<f4").reshape(4 * rate, 2).astype(float)
    early = round(rate * .08)
    clarity = 10 * np.log10((x[:early]**2).sum() / (x[early:]**2).sum())
    x[0] -= 1
    bands = {}
    for hz in (63, 125, 250, 500, 1000, 2000, 4000, 8000):
        filt = butter(4, [hz / np.sqrt(2), hz * np.sqrt(2)], "bandpass", fs=rate, output="sos")
        bands[hz] = statistics(sosfilt(filt, x, axis=0), rate)
    return {"rate": rate, "room_percent": percent, "direct_plus_wet_c80_db": round(float(clarity), 4),
            "wet": statistics(x, rate), "wet_octaves_hz": bands}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("room_test", type=Path, help="built room_test executable")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error(f"{args.out} already exists")
    rows = []
    for rate in (44100, 48000, 96000):
        for amount in (100, 150, 200):
            row = measure(args.room_test.resolve(strict=True), rate, amount)
            print(rate, amount, [v["t30_s"] for v in row["wet_octaves_hz"].values()])
            rows.append(row)
    text = json.dumps(rows, indent=2, allow_nan=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as f:
        f.write(text + "\n")


if __name__ == "__main__":
    main()
