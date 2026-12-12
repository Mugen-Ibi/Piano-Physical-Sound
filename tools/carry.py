"""Compare recorded and rendered piano tails in score-defined gaps.

The CSV describes notes, not damper travel, measured key speeds or room
reflections. These are continuity checks on a mix, not string decay estimates.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from ensemble import RATE, SECONDS, SPLITS, read_audio


BANDS = ((25, 12800), (25, 250), (250, 1000), (1000, 4000), (4000, 12800))
BASS = ((25, 180),)
GATE_DB = -30
FLOOR_DB = -70
GUARD = round(.010 * RATE)


def annotations(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f, delimiter=";")
        notes = []
        for row in rows:
            pitch = int(row["Pitch"])
            start, end = float(row["Start"]), float(row["End"])
            if (row["Instrument"] != "Piano" or not 21 <= pitch <= 108
                    or not 0 <= start < end <= 3600 or not 1 <= int(row["Velocity"]) <= 127):
                raise ValueError(f"{path}: invalid annotated note")
            if start < SECONDS:
                notes.append((round(start * RATE), round(min(end, SECONDS) * RATE), pitch))
    if not notes:
        raise ValueError(f"{path}: no notes in excerpt")
    return sorted(notes)


def windows(notes, *, bass=False):
    # Merge touching or overlapping holds before searching for a gap.
    # Keep only the last end per key, as ensemble.py clips same-key overlaps.
    # The comparison window starts after the last relevant strike in each span.
    spans = []
    active = {}
    for start, end, key in notes:
        if bass and key > 54:
            continue
        if not spans or start > spans[-1][2]:
            spans.append((start, start, end))
            active.clear()
        active[key] = end
        spans[-1] = (spans[-1][0], start, max(active.values()))

    for i, (_, start, end) in enumerate(spans):
        if i + 1 == len(spans) and not bass:
            break  # Full gaps require a subsequent attack within the excerpt.
        following = spans[i + 1][0] if i + 1 < len(spans) else RATE * SECONDS
        gap = following - end
        if bass:
            # No new key <= F#3; higher pitches can continue sounding.
            width = round(.100 * RATE)
            if end - start < width + 2 * GUARD:
                continue
            for ms in (120, 370):
                offset = round(ms * RATE / 1000)
                if gap >= offset + width + GUARD:
                    yield f"bass_{ms}_{ms + 100}_ms", end - GUARD - width, end + offset, width
        else:
            # Same Hann window on both sides, shortened for staccato.
            width = min(round(.080 * RATE), min(end - start, gap) - 2 * GUARD)
            if width >= round(.025 * RATE):
                group = "short" if gap < RATE // 10 else "long"
                yield group, end - GUARD - width, following - GUARD - width, width


def powers(x, start, width, bands):
    segment = x[start:start + width]
    if len(segment) != width or not np.isfinite(segment).all():
        raise ValueError("Invalid audio window")
    n = 1 << (width - 1).bit_length()
    spectrum = np.fft.rfft(segment * np.hanning(width)[:, None], n, axis=0)
    power = (abs(spectrum)**2).sum(axis=1)  # do not cancel antiphase notes
    freq = np.fft.rfftfreq(n, 1 / RATE)
    return np.array([power[(freq >= lo) & (freq < hi)].sum() for lo, hi in bands])


def compare(notes, recording, candidate):
    rows = []
    for bass in (False, True):
        bands = BASS if bass else BANDS
        for group, held, tail, width in windows(notes, bass=bass):
            before = np.stack([powers(x, held, width, BANDS[:1] + bands)
                               for x in (recording, candidate)])
            if before[0, 0] <= 0:
                continue
            if before[1, 0] <= 0:
                raise ValueError("Silent render during an annotated hold")
            after = np.stack([powers(x, tail, width, bands) for x in (recording, candidate)])
            floor = before[:, :1] * 10**(FLOOR_DB / 10)
            change = 10 * np.log10(np.maximum(after, floor) / np.maximum(before[:, 1:], floor))
            # Only the recording determines which comparisons are eligible.
            for j, (low, high) in enumerate(bands):
                if before[0, j+1] >= before[0, 0] * 10**(GATE_DB / 10):
                    rows.append((group, f"{low}-{high}", *change[:, j]))
    return rows


def summarize(rows):
    result = {}
    for group in ("short", "long", "bass_120_220_ms", "bass_370_470_ms"):
        values = {}
        for lo, hi in (BASS if group.startswith("bass") else BANDS):
            band = f"{lo}-{hi}"
            pairs = [(r, m) for g, b, r, m in rows if g == group and b == band]
            stats = dict(count=len(pairs))
            if pairs:
                ref, model = np.asarray(pairs).T
                for key, v in (("reference_mean", ref), ("model_mean", model),
                               ("bias", model - ref), ("mae", abs(model - ref))):
                    stats[key] = round(float(v.mean()), 4)
            values[band] = stats
        result[group] = values
    return result


def measure(split, ref, music):
    details, pooled = {}, []
    for i in SPLITS[split]:
        notes = annotations(ref / f"{i}.csv")
        rows = compare(notes, read_audio(ref / f"{i}.wav", reference=True),
                       read_audio(music / f"{i}-candidate.wav"))
        details[str(i)] = summarize(rows)
        pooled.extend(rows)
    return dict(split=split, rate=RATE, guard_ms=10, held_gate_db=GATE_DB, floor_db=FLOOR_DB,
                summary=summarize(pooled), by_excerpt=details)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=SPLITS, required=True)
    parser.add_argument("--ref", type=Path, required=True, help="PCD WAV and CSV folder")
    parser.add_argument("--music", type=Path, required=True, help="ensemble.py --keep folder")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"{args.out} already exists")
    report = measure(args.split, args.ref, args.music)
    text = json.dumps(report, indent=2, allow_nan=False)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as f:
        f.write(text + "\n")
    for group, bands in report["summary"].items():
        print(group, next(iter(bands.values())))


if __name__ == "__main__":
    main()
