"""Audit low-frequency power after key release in existing local renders.

Use ensemble.py with --keep, optionally dampers.py with --keep on development
data. No synthesis, playback or downloads. Overlap, the recording environment
and uncertain key-up timing limit attribution of any measured thump.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, resample_poly, sosfilt, sosfiltfilt

import dampers
import ensemble
from keybed import aggregate


RATE = 12000
NOTES = ("G2", "G3", "D4", "A4")
BANDS = ((35, 73), (80, 160), (35, 5000))


def db(power):
    return 10 * np.log10(np.maximum(1e-15, power))


def filtered(x, low, high, order):
    sos = butter(order, (low, high), fs=RATE, btype="bandpass", output="sos")
    return sosfiltfilt(sos, x, axis=0)


def pulse(take, name, *, reference):
    """Power relative to attack, with the render folded to match Aalto mono."""
    rate, pcm = take
    channels = () if reference else (2,)
    if (name not in NOTES or not 32000 <= rate <= 192000 or pcm.ndim == 0
            or pcm.shape[1:] != channels or pcm.dtype.kind not in "if"
            or len(pcm) < rate or not np.isfinite(pcm).all()):
        raise ValueError(f"Invalid release recording for {name}")
    key, delay, _ = dampers.NOTES[name]
    f0 = 440 * 2**((key - 69) / 12)
    x = pcm.astype(float) if reference else pcm.mean(axis=1, dtype=float)
    # Keep onset and estimated release consistent with dampers.response.
    sos = butter(5, (.75 * f0, 5000), fs=rate, btype="bandpass", output="sos")
    attack = abs(sosfilt(sos, x))
    peak = attack.max()
    if not 1e-9 < peak < np.inf:
        raise ValueError(f"Missing string attack for {name}")
    onset = np.argmax(attack > .06 * peak) / rate if reference else .1
    start, release = round(onset * RATE), round((onset + delay) * RATE)
    y = resample_poly(x, RATE, rate)
    if release + 380 * 12 > len(y):
        raise ValueError(f"Short release for {name}")
    base = np.mean(filtered(y, 25, 5400, 5)[start+240:start+2400]**2)
    if not 1e-24 < base < np.inf:
        raise ValueError(f"No attack power for {name}")
    low = filtered(y, 35, min(.68 * f0, 180), 9)

    def level(a, b):
        return float(db(np.mean(low[release+12*a:release+12*b]**2) / base))

    maximum, at = max((level(c-25, c+25), c) for c in range(25, 260, 5))
    pre, post = level(-200, -50), level(45, 190)
    return dict(peak_db=maximum, peak_ms=at, pre_db=pre, post_db=post,
                rise_db=post-pre, late_db=level(240, 380))


def aalto(folder, reference):
    report = json.loads((folder / "damp.json").read_text(encoding="utf-8"))
    velocity, depth = report["velocity"], report["part_cc64"]
    rows = {(r["note"], r["mode"]): r for r in report["relative_db"]}
    if (not 1 <= velocity <= 127 or not 1 <= depth <= 126 or report["ms"] != dampers.TIMES
            or len(rows) != len(report["relative_db"])):
        raise ValueError("Invalid dampers.py report")
    groups = {mode: [] for mode in dampers.TIMES}
    detail = {}
    for name in NOTES:
        key, delay, _ = dampers.NOTES[name]
        detail[name] = {}
        # takes checks the SHA-256 of each three-take file before splitting.
        takes = dampers.takes(reference, name)
        for mode, take, cc in zip(dampers.TIMES, takes, (0, depth, 127), strict=True):
            score = folder / "damp" / f"{name}-{mode}.piano"
            lines = ["piano 1", "tempo 0 60", f"pedal 0 {cc}", f"n 0.1 {key} {delay} {velocity}",
                     "pedal 2.6 0", "end 3"]
            row = rows.get((name, mode))
            if not row or row["cc64"] != cc or score.read_text(encoding="ascii").splitlines() != lines:
                raise ValueError(f"Unexpected damper score for {name} {mode}")
            render = wavfile.read(score.with_suffix(".wav"))
            a = pulse(take, name, reference=True)
            b = pulse(render, name, reference=False)
            # dampers.py records rounded responses, not hashes of its renders.
            rate, pcm = render
            response = dampers.response((rate, pcm[round(.1 * rate):]), name, mode)
            if not np.array_equal(response.round(2), row["model"]):
                raise ValueError(f"Damper response differs from report for {name} {mode}")
            groups[mode].append((a, b))
            detail[name][mode] = {"reference": a, "model": b}
    return dict(velocity=velocity, part_cc64=depth, by_note=detail,
                summary={k: aggregate(v) for k, v in groups.items()})


def releases(notes):
    """Select groups of key-ups by annotated timing alone, without audio gates."""
    notes = tuple(notes)
    for start, stop, key in notes:
        if not 0 <= start < stop <= 3600 or not 21 <= key <= 108:
            raise ValueError("Invalid score event")
    times = sorted({stop for _, stop, key in notes
                    if 55 <= key < 89 and .35 < stop < ensemble.SECONDS - .20})
    for j, t in enumerate(times):
        if j and t - times[j-1] < .010:
            continue
        if any(key < 55 and start < t+.20 and stop > t-.35 for start, stop, key in notes):
            continue
        # Allow a 5 ms alignment tolerance for an attack at the key-up.
        earlier = max((s for s, _, _ in notes if s < t-.005), default=0.)
        later = min((s for s, _, _ in notes if s >= t-.005), default=ensemble.SECONDS)
        yield t, t - earlier > .14, later - t > .155


def passage(clip, events):
    """Compare stereo powers before and after the annotated release.

    Absolute levels are digital dBFS, not calibrated SPL. The relative
    measure removes one broadband level per recording, not per event.
    """
    if clip.shape != (ensemble.SECONDS * ensemble.RATE, 2) or not np.isfinite(clip).all():
        raise ValueError("Expected the entire stereo excerpt")
    x = resample_poly(clip, RATE, ensemble.RATE, axis=0)
    signals = {f"{a}_{b}": filtered(x, a, b, 6) for a, b in BANDS}
    base = np.mean(signals["35_5000"]**2)
    if not 1e-15 < base < np.inf:
        raise ValueError("No in-band power in excerpt")
    for t, _, _ in events:
        values = {}
        for name, y in signals.items():
            pre = np.mean(y[round((t-.190)*RATE):round((t-.045)*RATE)]**2)
            post = np.mean(y[round((t+.045)*RATE):round((t+.190)*RATE)]**2)
            values[f"{name}_dbfs"] = db(post)
            values[f"{name}_db"] = db(post) - db(base)
            values[f"{name}_rise_db"] = db(post) - db(pre)
        yield values


def music(folder, reference, split, *, hall=False):
    suffix = "200" if hall else ""
    report = json.loads((folder / f"pcd{suffix}.json").read_text(encoding="utf-8"))
    # Verify the whole split before opening any recordings. Never interpolate
    # paths from an untrusted report, even for the first row.
    if (split not in ensemble.SPLITS or report["split"] != split or report["seconds"] != ensemble.SECONDS
            or report["analysis_rate"] != ensemble.RATE
            or tuple(r["id"] for r in report["details"]) != ensemble.SPLITS[split]):
        raise ValueError("Mismatched ensemble.py split or settings")
    room = report.get("candidate_room_percent", 100)
    if hall and room != 200:
        raise ValueError("Expected room 200 for hall comparison")
    groups = {"all": [], "no_recent_onset": [], "no_next_onset": []}
    counts = {}
    for i, row in zip(ensemble.SPLITS[split], report["details"], strict=True):
        score = folder / f"music{suffix}" / f"{i}.piano"
        recording = reference / f"{i}.wav"
        render = score.with_name(f"{i}-candidate.wav")
        if (ensemble.sha256(recording) != row["wav_sha256"] or ensemble.sha256(score) != row["score_sha256"]
                or ensemble.sha256(render) != row["candidate"]["wav_sha256"]):
            raise ValueError(f"Data not from the same ensemble run for {i}")
        notes = []
        for line in score.read_text(encoding="ascii").splitlines():
            if line.startswith("n "):
                _, start, key, duration, _ = line.split()
                notes.append((float(start), float(start) + float(duration), int(key)))
        if not notes or len(notes) != row["notes"]:
            raise ValueError(f"Unexpected note count for {i}")
        events = list(releases(notes))
        counts[i] = len(events)
        if not events:
            continue
        observed = passage(ensemble.read_audio(recording, True), events)
        model = passage(ensemble.read_audio(render), events)
        for (_, prior, following), a, b in zip(events, observed, model, strict=True):
            groups["all"].append((a, b))
            if prior:
                groups["no_recent_onset"].append((a, b))
            if following:
                groups["no_next_onset"].append((a, b))
    return dict(room=room, engine_sha256=report["engines"]["candidate"]["sha256"],
                releases_by_excerpt=counts, summary={k: aggregate(v) for k, v in groups.items()})


def measure(folder, pcd, split, *, aalto_ref=None, hall=False):
    if split != "dev" and aalto_ref is not None:
        raise ValueError("Aalto examples are development data only")
    result = dict(split=split, analysis_rate=RATE, pcd=music(folder, pcd, split))
    if hall:
        result["hall"] = music(folder, pcd, split, hall=True)
        if result["hall"]["engine_sha256"] != result["pcd"]["engine_sha256"]:
            raise ValueError("Different builds for room settings")
    if aalto_ref is not None:
        result["aalto"] = aalto(folder, aalto_ref)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="pcd.json and music/ from ensemble.py")
    parser.add_argument("--split", required=True, choices=ensemble.SPLITS)
    parser.add_argument("--pcd", required=True, type=Path, help="PCD reference folder")
    parser.add_argument("--aalto", type=Path, help="development only, requires damp.json and damp/ in folder")
    parser.add_argument("--hall", action="store_true", help="also compare pcd200.json and music200/")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.aalto is not None and args.split != "dev":
        parser.error("--aalto is for --split dev only")
    if args.out.exists():
        parser.error(f"{args.out} already exists")
    data = measure(args.folder, args.pcd, args.split, aalto_ref=args.aalto, hall=args.hall)
    text = json.dumps(data, indent=2, allow_nan=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")
    for name in ("pcd", "hall"):
        if name in data:
            print(name, "35-73 Hz", data[name]["summary"]["all"].get("35_73_db", "No releases"))
    if "aalto" in data:
        for mode, summary in data["aalto"]["summary"].items():
            print(mode, "peak MAE (dB)", summary["peak_db"]["mae"])


if __name__ == "__main__":
    main()
