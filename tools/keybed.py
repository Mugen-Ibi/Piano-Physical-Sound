"""Measure low-frequency body radiation in tones and annotated performances.

Read the outputs of grand.py, ensemble.py and optionally dampers.py. Never
render, play audio or fetch a reference. Report power, not source identity.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfiltfilt

import dampers
import ensemble


RATE = 12000
WINDOWS = [(0, 90), (65, 200), (200, 450)]
BANDS = [(80, 120), (40, 75), (125, 155), (40, 155)]


def stats(pairs):
    values = np.array(pairs, dtype=float)
    if not len(values) or not np.isfinite(values).all():
        raise ValueError("No finite observations")
    ref, model = values.T
    error = model - ref
    return dict(count=len(error), reference=round(float(ref.mean()), 4), model=round(float(model.mean()), 4),
                bias=round(float(error.mean()), 4), mae=round(float(abs(error).mean()), 4))


def db(power):
    return 10 * np.log10(np.maximum(1e-14, power))


def spectrum(x):
    if len(x) < 3 or len(x) > 4096:
        raise ValueError("Invalid analysis window")
    w = np.hanning(len(x))
    z = np.fft.rfft(x * w[:, None], n=4096, axis=0)
    return z, 2 / (4096 * (w @ w))


def integrate(power, low, high):
    f = np.fft.rfftfreq(4096, 1 / RATE)
    return power[(f >= low) & (f < high)].sum()


def tone(rate, pcm, mono=False):
    if (rate < RATE or pcm.ndim not in (1, 2) or len(pcm) < rate * .45
            or (pcm.ndim == 2 and pcm.shape[1] != 2) or (pcm.ndim == 1 and not mono)):
        raise ValueError("Invalid tone format")
    x = pcm[:round(rate * 2)].astype(float)
    if x.ndim == 1:
        x = x[:, None]
    if mono:
        x = x.mean(axis=1, keepdims=True)
    x = resample_poly(x, RATE, rate, axis=0)
    x = sosfiltfilt(butter(3, 25, "highpass", fs=RATE, output="sos"), x, axis=0)
    peak = abs(x).max(axis=1)
    x = x[np.argmax(peak >= .12 * peak.max()):]
    if not np.isfinite(peak).all() or peak.max() < 1e-8 or len(x) < round(.45 * RATE):
        raise ValueError("Silent, non-finite or truncated tone")
    level = np.mean(x[240:2400]**2)
    measures = {}
    for a, b in WINDOWS:
        z, norm = spectrum(x[12*a:12*b])
        power = (abs(z)**2).mean(axis=1) * norm
        for lo, hi in BANDS:
            measures[f"{lo}_{hi}_hz_{a}_{b}_ms"] = max(-65., float(db(integrate(power, lo, hi) / level)))
    return measures


def aggregate(rows):
    if not rows:
        return {}
    return {key: stats([(a[key], b[key]) for a, b in rows]) for key in rows[0][0]}


def eligible(notes, clearance=.35):
    """Input tuples are (onset, release, MIDI pitch), clipped as in ensemble.py."""
    ends = {}
    for start, stop, pitch in notes:
        if not 0 <= start < stop <= 3600 or not 21 <= pitch <= 108:
            raise ValueError("Invalid score event")
        if start < ensemble.SECONDS:
            ends.setdefault(start, []).append((stop, pitch))
    times = sorted(ends)
    last, low_release, release = -10., -10., -10.
    for start, following in zip(times, times[1:] + [ensemble.SECONDS]):
        group = ends[start]
        if (start >= .105 and start - last >= .105 and following - start >= .105
                and min(k for _, k in group) >= 55 and start - low_release > clearance and start - release >= -.0001):
            yield start, len(group), following - start
        for stop, pitch in group:
            release = max(release, stop)
            if pitch <= 54:
                low_release = max(low_release, stop)
        last = start


def passage(clip, attacks):
    y = resample_poly(clip, RATE, ensemble.RATE, axis=0)
    low = sosfiltfilt(butter(5, (80, 120), "bandpass", fs=RATE, output="sos"), y, axis=0)
    wide = sosfiltfilt(butter(5, (35, 5500), "bandpass", fs=RATE, output="sos"), y, axis=0)
    for time, _, gap in attacks:
        start = round(RATE * time)
        z, _ = spectrum(y[start:start+1080])
        power = (abs(z)**2).mean(axis=1)
        total = integrate(power, 35, 5500)
        if total <= 0 or not np.isfinite(total):
            raise ValueError("Invalid or empty attack")
        bands = {f"{a}_{b}_hz": db(integrate(power, a, b) / total) for a, b in BANDS}
        pre, _ = spectrum(y[start-1080:start])
        before = integrate((abs(pre)**2).mean(axis=1), 80, 120)
        bands["rise_80_120_hz"] = db(integrate(power, 80, 120)) - db(before)
        side = abs((z[:, 0] - z[:, 1]) / 2)**2
        bands["side_80_120_hz"] = db(integrate(side, 80, 120) / max(1e-14, integrate(power, 80, 120)))
        den = np.mean(wide[start:start+1080]**2)
        trace = {}
        for a, b in [(0, 25), (25, 50), (50, 75), (75, 100), (100, 150), (150, 200)]:
            if b * .001 + .005 <= gap:
                energy = np.mean(low[start+12*a:start+12*b]**2)
                trace[f"{a}_{b}_ms"] = db(energy / max(1e-20, den))
        yield bands, trace


def music(folder, reference, split):
    report = json.loads((folder / "pcd.json").read_text(encoding="utf-8"))
    if report["split"] != split or tuple(row["id"] for row in report["details"]) != ensemble.SPLITS[split]:
        raise ValueError("Mismatched ensemble.py report")
    groups = {"all": [], "single": [], "chord": [], "clear_1500_ms": []}
    trace, counts = {}, {}
    for row in report["details"]:
        i = row["id"]
        score = folder / "music" / f"{i}.piano"
        recording = reference / f"{i}.wav"
        render = folder / "music" / f"{i}-candidate.wav"
        if (ensemble.sha256(recording) != row["wav_sha256"] or ensemble.sha256(score) != row["score_sha256"]
                or ensemble.sha256(render) != row["candidate"]["wav_sha256"]):
            raise ValueError(f"Data not from the same ensemble run for {i}")
        notes = []
        for line in score.read_text(encoding="ascii").splitlines():
            if line.startswith("n "):
                _, start, key, length, _ = line.split()
                notes.append((float(start), float(start) + float(length), int(key)))
        if not notes or len(notes) != row["notes"]:
            raise ValueError(f"Missing notes for {i}")
        events = list(eligible(notes))
        clear = {time for time, _, _ in eligible(notes, 1.5)}
        counts[i] = len(events)
        if not events:
            continue
        ref = passage(ensemble.read_audio(recording, True), events)
        model = passage(ensemble.read_audio(render), events)
        for (time, n, _), (a, t), (b, u) in zip(events, ref, model, strict=True):
            groups["all"].append((a, b))
            groups["single" if n == 1 else "chord"].append((a, b))
            if time in clear:
                groups["clear_1500_ms"].append((a, b))
            for k in t:
                trace.setdefault(k, []).append((t[k], u[k]))
    return dict(attacks_by_excerpt=counts, ratios={k: aggregate(v) for k, v in groups.items()},
                envelope_80_120_hz={k: stats(v) for k, v in trace.items()})


def measure(folder, plath, pcd, aalto=None):
    report = json.loads((folder / "tones.json").read_text(encoding="utf-8"))
    split = report["split"]
    if split not in ensemble.SPLITS or report["layers"] != ["f=102"]:
        raise ValueError("Expected grand.py dev/holdout f=102")
    keys = [k for k in range(54, 77) if (k % 3 == 1) == (split == "holdout")]
    rows = [r["key"] for r in report["recordings"] if r["velocity"] == 102 and 54 <= r["key"] <= 76]
    if sorted(rows) != keys:
        raise ValueError("Missing or duplicated middle register")
    pairs = [(tone(*wavfile.read(plath / f"{k}-f.wav")),
              tone(*wavfile.read(folder / "tones" / f"{k}-102.wav"))) for k in keys]
    out = dict(split=split, units="dB", keys=keys, plath=aggregate(pairs), pcd=music(folder, pcd, split))
    if aalto is not None:
        groups = {"dry": [], "part": [], "full": []}
        for key in ("G3", "D4", "A4"):
            for mode, take in zip(groups, dampers.takes(aalto, key), strict=True):
                x = wavfile.read(folder / "damp" / f"{key}-{mode}.wav")
                groups[mode].append((tone(*take, mono=True), tone(*x, mono=True)))
        out["aalto"] = {mode: aggregate(data) for mode, data in groups.items()}
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="tones.json, tones/, pcd.json, music/ and optionally damp/")
    parser.add_argument("--plath", type=Path, required=True)
    parser.add_argument("--pcd", type=Path, required=True)
    parser.add_argument("--aalto", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    data = measure(args.folder, args.plath, args.pcd, args.aalto)
    with args.out.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")
    print(data["pcd"]["ratios"]["all"].get("80_120_hz", "No eligible attacks"))
