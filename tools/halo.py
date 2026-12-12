"""Compare off-partial power in the Aalto dry and full-pedal takes.

This residual can include beating, transients, room response and noise. It
does not identify sympathetic strings in isolation. Match the mono recordings
by averaging the two channels of each render before analysis.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from acoustics import estimate_partials
from dampers import NOTES, takes


START_MS = (110, 907, 1620)
WINDOW_MS = 500


def residual(signal, rate, pitch, stiffness, starts):
    # Zero padding to one second gives 1 Hz bins, not 1 Hz resolution.
    hz = np.arange(rate // 2 + 1)
    band = (hz > max(.75 * pitch, 40)) & (hz < min(3300, 16 * pitch))
    f = hz[band]
    n = np.arange(1, 60)
    lines = pitch * n * np.sqrt((1 + stiffness * n**2) / (1 + stiffness))
    distance = np.min(abs(f[:, None] - lines), axis=1)
    outside = distance > np.maximum(9, .008 * f)
    result = []
    for ms in starts:
        first, end = round(rate * ms / 1000), round(rate * (ms + WINDOW_MS) / 1000)
        if end > len(signal):
            raise ValueError(f"Short recording at {ms} ms")
        y = signal[first:end]
        spectrum = abs(np.fft.rfft(y * np.hanning(len(y)), rate)) ** 2
        power = spectrum[band]
        total, spill = power.sum(), power[outside].sum()
        if not 0 < spill <= total < np.inf:
            raise ValueError(f"Invalid spectral energy at {ms} ms")
        result.append(float(10 * np.log10(spill / total)))
    return result


def analyze(take, note, full, *, reference):
    rate, pcm = take
    channels = () if reference else (2,)
    if (not 32000 <= rate <= 192000 or pcm.dtype.kind not in "if"
            or pcm.ndim == 0 or pcm.shape[1:] != channels
            or len(pcm) < round(1.2 * rate) or not np.isfinite(pcm).all()):
        raise ValueError(f"Invalid audio for {note}")
    nominal = 440 * 2 ** ((NOTES[note][0] - 69) / 12)
    sos = butter(4, [max(23, .75 * nominal), 6000], btype="bandpass", fs=rate, output="sos")
    x = pcm.astype(float)
    y = sosfilt(sos, x if reference else x.mean(axis=1))
    peak = abs(y).max()
    if not 1.e-9 < peak < np.inf:
        raise ValueError(f"Silent or non-finite take for {note}")
    onset = np.argmax(abs(y) > .06 * peak) if reference else round(.1 * rate)
    y = y[onset:]
    # estimate_partials uses 1.2 s in the bass and 650 ms above 180 Hz.
    duration = round(1.2 * rate)
    fit = y[:duration]
    if len(fit) < duration or not np.any(fit):
        raise ValueError(f"Missing onset for {note}")
    pitch, b, _ = estimate_partials(np.column_stack((fit, fit)), rate, nominal)
    if not b:
        raise ValueError(f"Cannot fit stiff-string partials for {note}")
    return residual(y, rate, pitch, b, START_MS if full else START_MS[:1])


def levels(note, dry, full, *, reference):
    first, = analyze(dry, note, False, reference=reference)
    sustained = analyze(full, note, True, reference=reference)
    row = {"dry_110_610_ms": first}
    for ms, value in zip(START_MS, sustained, strict=True):
        row[f"full_{ms}_{ms + WINDOW_MS}_ms"] = value
    row["full_minus_dry_110_610_ms"] = sustained[0] - first
    return row


def measure(ref, damp):
    rows = {}
    for note in NOTES:
        dry, _, full = takes(ref, note)
        observed = levels(note, dry, full, reference=True)
        rendered = levels(note, wavfile.read(damp / f"{note}-dry.wav"),
                          wavfile.read(damp / f"{note}-full.wav"), reference=False)
        rows[note] = dict(reference=observed, model=rendered)
    summary = {}
    for key in next(iter(rows.values()))["reference"]:
        a, b = np.array([(row["reference"][key], row["model"][key]) for row in rows.values()]).T
        summary[key] = dict(count=len(a), reference_mean=round(float(a.mean()), 5),
                            model_mean=round(float(b.mean()), 5), bias=round(float((b-a).mean()), 5),
                            mae=round(float(abs(b-a).mean()), 5))
    return dict(units="dB", summary=summary, by_note=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ref", type=Path, required=True, help="Aalto *_np_pp_fp.wav folder")
    parser.add_argument("--damp", type=Path, required=True, help="dampers.py --keep folder")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} already exists")
    report = measure(args.ref, args.damp)
    text = json.dumps(report, indent=2, allow_nan=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as f:
        f.write(text + "\n")
    for key, row in report["summary"].items():
        print(key, "mae", row["mae"], "bias", row["bias"])


if __name__ == "__main__":
    main()
