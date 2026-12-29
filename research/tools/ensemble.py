"""Compare two Atelier builds against PCD's isolated R4 piano recordings."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
from typing import NamedTuple

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


SPLITS = {"dev": (5, 18, 27, 32, 73), "holdout": (7, 22, 45, 66, 78)}
RATE, SECONDS = 44100, 12
WINDOW, HOP = RATE // 10, RATE // 50
EDGES = np.r_[25., 50 * np.exp2(np.arange(25) / 3)]
FLOOR_DB, GATE_DB = -50., -35.


class Features(NamedTuple):
    active: np.ndarray
    values: dict
    frame_db: np.ndarray
    integrated_db: np.ndarray
    envelope_db: np.ndarray


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(annotation):
    # At 60 QPM one quarter note is exactly one second.
    with annotation.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    if not rows or any(row["Instrument"] != "Piano" for row in rows):
        raise ValueError(f"{annotation}: expected piano notes only")
    notes = sorted((int(r["Pitch"]), float(r["Start"]), float(r["End"]),
                    int(r["Velocity"])) for r in rows)
    clipped = 0
    events = []
    lines = ["piano 1", "tempo 0 60"]
    commands = []
    for i, (pitch, on, off, velocity) in enumerate(notes):
        if not (0 <= on < off <= 3600 and 21 <= pitch <= 108 and 1 <= velocity <= 127):
            raise ValueError(f"{annotation}: invalid note {notes[i]}")
        if i + 1 < len(notes) and notes[i+1][0] == pitch and off > notes[i+1][1]:
            clipped += int(off - notes[i+1][1] > 1e-8)
            off = notes[i+1][1]
        if off - on < .001:
            raise ValueError(f"{annotation}: cannot represent note {notes[i]}")
        lines.append(f"n {on:.12f} {pitch} {off-on:.12f} {velocity}")
        events.extend(((pitch, 1, on, velocity), (pitch, 0, off, 0)))
        # Mirror the emitted decimal beats, including the two additions
        # before rounding to samples. This is a single 60 QPM annotation,
        # not a parser for the full notation language.
        beat, length = float(f"{on:.12f}"), float(f"{off-on:.12f}")
        commands.append((beat*60/60, (beat + length)*60/60, pitch, velocity))
    lines.append(f"end {SECONDS}")
    return (os.linesep.join(lines) + os.linesep).encode("ascii"), sorted(events), clipped, commands


def write_score(annotation, score):
    source, events, clipped, _ = prepare(annotation)
    score.write_bytes(source)
    return events, clipped


def timeline(commands):
    from research.framework.native import Event
    from research.framework.render import frame_at
    ordered = []
    previous = {}
    for on, off, pitch, velocity in sorted(commands, key=lambda n: n[0]):
        if pitch in previous:
            i = previous[pitch]
            if ordered[i][0] > on + 1e-8:
                raise ValueError("Overlapping note in the normalized event list")
            if ordered[i][0] > on:
                ordered[i] = (on, Event.off(frame_at(on), pitch))
        ordered.append((on, Event.on(frame_at(on), pitch, velocity)))
        previous[pitch] = len(ordered)
        ordered.append((off, Event.off(frame_at(off), pitch)))
    ordered.sort(key=lambda e: e[0])
    # Seven annotations in the original study end after the reference file.
    return max(SECONDS, ordered[-1][0]), [event for _, event in ordered]


def render(exe, score, events, output, room=None, *, plate=None, dynamics=None):
    # Atelier only opens ordinary files in the CLI's working directory.
    result = subprocess.run([exe, "events", score.name], cwd=score.parent, check=True,
                            stdout=subprocess.PIPE, text=True)
    played = sorted((pitch, kind, t, velocity if kind == 1 else 0)
                    for t, kind, pitch, velocity in map(json.loads, result.stdout.splitlines()))
    if len(played) != len(events) or not np.allclose(played, events, atol=1e-8, rtol=0):
        raise ValueError(f"{exe.name}: playback events differ for {score.name}")
    options = []
    for name, value in (("--room", room), ("--plate", plate), ("--dynamics", dynamics)):
        if value is not None:
            options.extend((name, str(value)))
    subprocess.run([exe, "render", score.name, output.name, *options], cwd=score.parent, check=True)


def read_audio(path, reference=False):
    rate, data = wavfile.read(path)
    frames = rate * SECONDS
    if (data.ndim != 2 or data.shape[1] != 2 or len(data) < frames
            or reference and (rate != RATE or len(data) != frames)):
        raise ValueError(f"{path}: expected a stereo recording covering {SECONDS} s")
    # scipy returns 24-bit PCM left justified in int32.
    if data.dtype.kind != "i":
        raise ValueError(f"{path}: expected signed PCM")
    x = data[:frames].astype(float) / (2 ** (8 * data.dtype.itemsize - 1))
    if not np.any(x):
        raise ValueError(f"{path}: silent")
    return x if rate == RATE else resample_poly(x, RATE, rate, axis=0)


def db(power):
    return 10 * np.log10(np.maximum(power, 1.e-12))


def shape_db(bands):
    total = bands.sum(axis=-1, keepdims=True)
    return np.maximum(FLOOR_DB, db(bands / np.maximum(total, 1.e-30)))


def features(x, active=None):
    # Combine left/right powers, avoiding cancellation from a mono downmix.
    windows = np.lib.stride_tricks.sliding_window_view(x, WINDOW, axis=0)[::HOP]
    power = np.sum(np.abs(np.fft.rfft(windows * np.hanning(WINDOW))) ** 2, axis=1)
    freq = np.fft.rfftfreq(WINDOW, d=1 / RATE)
    index = np.searchsorted(freq, EDGES)
    power = power[:, :index[-1]]
    bands = np.add.reduceat(power, index[:-1], axis=1)
    levels = bands.sum(axis=1)
    if active is None:
        threshold = np.percentile(levels, 95) * 10 ** (GATE_DB / 10)
        active = levels > threshold
    if not active.any() or levels[active].sum() <= 0:
        raise ValueError("no usable signal in active frames")
    # Only the reference sets the gate, shared by both candidates.
    bands = bands[active]
    envelope = db(levels[active] / levels[active].mean())
    spectrum = power[active, index[0]:].sum(axis=0)
    hz = freq[index[0]:index[-1]]
    metrics = {
        "centroid_hz": float(np.average(hz, weights=spectrum)),
        "high_db": float(db(spectrum[hz >= 4000].sum() / spectrum.sum())),
        "side_db": float(db(np.sum((x[:, 0] - x[:, 1])**2) / (2 * np.sum(x**2)))),
        "dynamic_range_db": float(np.percentile(envelope, 90) - np.percentile(envelope, 10)),
    }
    return Features(active, metrics, shape_db(bands), shape_db(bands.sum(axis=0)), envelope)


def compare(reference, x):
    test = features(x, reference.active)
    errors = {name + "_mae": abs(v - reference.values[name]) for name, v in test.values.items()}
    for name, a, b in (("spectral_db", test.frame_db, reference.frame_db),
                       ("integrated_spectral_db", test.integrated_db, reference.integrated_db),
                       ("envelope_db", test.envelope_db, reference.envelope_db)):
        errors[name] = float(np.sqrt(np.mean((a - b)**2)))
    return {"values": test.values, "errors": errors}


def evaluate(number, root, work, engines, room=None, *, plate=None, dynamics=None, memory=None):
    wav, csv_path = root / f"{number}.wav", root / f"{number}.csv"
    score = work / f"{number}.piano"
    source, events, clipped, commands = prepare(csv_path)
    if memory is None:
        score.write_bytes(source)
    elif len(engines) != 1 or any(opt is not None for opt in (room, plate, dynamics)):
        raise ValueError("The memory path uses one library and its own controls")
    reference = features(read_audio(wav, reference=True))
    row = {
        "id": number, "notes": len(events) // 2, "clipped_overlaps": clipped,
        "active_frames": int(reference.active.sum()), "frames": len(reference.active),
        "wav_sha256": sha256(wav), "csv_sha256": sha256(csv_path),
        "score_sha256": hashlib.sha256(source).hexdigest(), "reference": reference.values,
    }
    for label, exe in engines.items():
        if memory is not None:
            memory.check(exe, ())
            checksum, pcm = memory.performance(*timeline(commands))
            rate = memory.descriptor["rate"]
            x = pcm[:rate * SECONDS]
            if x.shape != (rate * SECONDS, 2) or not np.any(x):
                raise ValueError("Expected non-silent stereo covering the entire recording")
            row[label] = compare(reference, x if rate == RATE else resample_poly(x, RATE, rate, axis=0))
            row[label]["wav_sha256"] = checksum
            continue
        output = work / f"{number}-{label}.wav"
        if label == "candidate":
            render(exe, score, events, output, room, plate=plate, dynamics=dynamics)
        else:
            render(exe, score, events, output)
        row[label] = compare(reference, read_audio(output))
        row[label]["wav_sha256"] = sha256(output)
    return row


def run(exe, split, dest, workers, *, memory=None, root=Path("build-grand/ref/pcd")):
    """One study per binary. Both historical PCD splits are already open."""
    from concurrent.futures import ThreadPoolExecutor
    numbers = SPLITS[{"dev": "dev", "check": "holdout"}[split]]
    dest.mkdir(parents=True, exist_ok=False)

    def measure(number):
        row = evaluate(number, root, dest, {"candidate": exe}, memory=memory)
        row["synth"] = row["candidate"].pop("wav_sha256")
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(measure, numbers))
    report = dict(version=1, split=split, engine=sha256(exe), seconds=SECONDS, analysis_rate=RATE,
                  window=WINDOW, hop=HOP, band_edges_hz=EDGES.tolist(), band_floor_db=FLOOR_DB,
                  gate_db=GATE_DB, rows=rows)
    if memory is not None:
        report["render"] = memory.descriptor
    with (dest/"ensemble.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(report, f, allow_nan=False)
        f.write("\n")


def summarize(rows):
    summary = {}
    for key in rows[0]["baseline"]["errors"]:
        pairs = [(r["baseline"]["errors"][key], r["candidate"]["errors"][key]) for r in rows]
        summary[key] = {
            "baseline": statistics.mean(a for a, b in pairs),
            "candidate": statistics.mean(b for a, b in pairs),
            "candidate_minus_baseline": statistics.mean(b-a for a, b in pairs),
            "candidate_lower": sum(b < a for a, b in pairs),
            "ties": sum(a == b for a, b in pairs),
        }
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="baseline Atelier CLI executable")
    parser.add_argument("candidate", type=Path, help="candidate Atelier CLI executable")
    parser.add_argument("--split", choices=SPLITS, default="dev")
    parser.add_argument("--ref", type=Path, default=Path("build-grand/ref/pcd"),
                        help="folder of <id>.wav and <id>.csv, without zero padding")
    parser.add_argument("--out", type=Path, required=True, help="new JSON report")
    parser.add_argument("--keep", type=Path, help="new folder for generated scores and renders")
    parser.add_argument("--room", type=int, help="candidate room percentage (0..200), baseline stays at default")
    parser.add_argument("--plate", type=int, help="candidate soundboard radiation percentage (0..100)")
    parser.add_argument("--dynamics", type=int, help="candidate touch width percentage (60..140)")
    args = parser.parse_args()
    if args.room is not None and not 0 <= args.room <= 200:
        parser.error("--room must be in 0..200")
    if args.plate is not None and not 0 <= args.plate <= 100:
        parser.error("--plate must be in 0..100")
    if args.dynamics is not None and not 60 <= args.dynamics <= 140:
        parser.error("--dynamics must be in 60..140")
    engines = {"baseline": args.baseline.resolve(strict=True),
               "candidate": args.candidate.resolve(strict=True)}
    if args.out.exists():
        parser.error(f"{args.out} already exists")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "split": args.split, "seconds": SECONDS, "analysis_rate": RATE,
        "window": WINDOW, "hop": HOP, "band_edges_hz": EDGES.tolist(),
        "band_floor_db": FLOOR_DB, "gate_db": GATE_DB,
        "engines": {key: {"name": exe.name, "sha256": sha256(exe)}
                    for key, exe in engines.items()},
    }
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        for name in ("room", "plate", "dynamics"):
            value = getattr(args, name)
            if value is not None:
                report[f"candidate_{name}_percent"] = value
        work = args.keep or Path(tmp)
        if args.keep:
            work.mkdir(parents=True, exist_ok=False)
        rows = [evaluate(i, args.ref, work, engines, args.room, plate=args.plate, dynamics=args.dynamics)
                for i in SPLITS[args.split]]
    report["summary"] = summarize(rows)
    report["details"] = rows
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
