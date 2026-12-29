"""R108/R110. Compare saved Windows host entrances with uninterrupted playback."""
import argparse
import csv
import math
from pathlib import Path
from statistics import median
import sys
import wave

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.experiments.preroll106.measure import MOON, RATE, compare, db, frame, times


MODES = ("immediate", "pickup")
WINDOWS = ((0, 20), (0, 500), (4, 20), (4, 500))


def positions():
    score = Path(__file__).resolve().parents[3] / "examples" / f"{MOON}.piano"
    marks = times(score)[1]
    if len(marks) != 27:
        raise ValueError("expected 27 Moonlight section starts")
    return {MOON: [s for _, s in marks] + [409.25, 411.3],
            "inside": [0, 4, 6, 8, 8.5, 12, 13, 16, 20],
            "touch": [0, 4, 4.275, 8.75, 9],
            "spindle": [0, 3.375, 9.447142423809, 12.36, 18.559729364300]}


def samples(path, n):
    if path.stat().st_size != n*2*4:
        raise ValueError(f"invalid stereo length {path}")
    data = np.fromfile(path, dtype="<f4").reshape(n, 2)
    if not np.isfinite(data).all():
        raise ValueError(f"nonfinite samples {path}")
    return data


def read(root, song, starts):
    data = {}
    with (root / f"{song}.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            i, mode = int(r["index"]), r["mode"]
            if (not 0 <= i < len(starts) or mode not in MODES or (i, mode) in data
                    or frame(float(r["seconds"])) != frame(starts[i])):
                raise ValueError(f"unexpected position {song} {i} {mode} {r['seconds']}")
            for name in ("prep_ms", "first_ms"):
                r[name] = float(r[name])
                if not math.isfinite(r[name]) or r[name] < 0:
                    raise ValueError(f"bad {name} {song} {i} {mode}")
            data[i, mode] = r
    missing = [(s, m) for i, s in enumerate(starts) for m in MODES if (i, m) not in data]
    if missing:
        raise ValueError(f"missing {song} {missing}")
    for i, seconds in enumerate(starts):
        n = int(data[i, "immediate"]["frames"])
        if not RATE//2 <= n <= 2*RATE or n != int(data[i, "pickup"]["frames"]):
            raise ValueError(f"invalid frames {song} {seconds}")
        ref = samples(root / song / f"{i}-through.f32", n)
        pair = {}
        for mode in MODES:
            r = data[i, mode]
            if "lead" in r:
                lead = min(frame(seconds), RATE//250) if mode == "pickup" else 0
                if int(r["lead"]) != lead:
                    raise ValueError(f"invalid lead {song} {i} {mode}")
            test = samples(root / song / f"{i}-{mode}.f32", n)
            if r.get("lead") and int(r["lead"]):
                before = samples(root / song / f"{i}-before.f32", lead)
                intro = samples(root / song / f"{i}-lead.f32", lead)
                if intro[0].any():
                    raise ValueError(f"nonzero fade start {song} {i}")
                r["join"] = np.abs((test[0] - intro[-1]) - (ref[0] - before[-1])).max()
            for start, end in WINDOWS:
                a = start*RATE//1000
                r[start, end] = compare(ref[a:], test[a:], end-start)
            pair[mode] = r
        yield (song, seconds), pair


def level(value):
    return "NA" if value is None else f"{db(value):+.4f}" if value else "zero"


def stats(values):
    valid = [x for x in values if x is not None]
    return f"{level(median(valid))}/{level(max(valid))} n={len(valid)}" if valid else "NA n=0"


def summary(label, group):
    print(f"\n{label} n={len(group)}   median/max (linear before dB conversion)")
    for mode in MODES:
        for key in ("prep_ms", "first_ms"):
            v = [pair[mode][key] for pair in group.values()]
            print(f"  {mode} {key} {median(v):.6f}/{max(v):.6f}")
    for w in WINDOWS:
        print(f"  {w[0]}..{w[1]} ms")
        for mode in MODES:
            rows = [pair[mode][w] for pair in group.values()]
            print(f"    {mode} absolute_dBFS", stats([r["error_rms"] for r in rows]),
                  "relative_dB", stats([r["relative"] for r in rows]),
                  "exact", sum(r["exact"] for r in rows))
        delta = {k: p["pickup"][w]["error_rms"]-p["immediate"][w]["error_rms"]
                 for k, p in group.items()}
        print("    improved", sum(x < 0 for x in delta.values()),
              "tied", sum(x == 0 for x in delta.values()), "worse", [k for k, x in delta.items() if x > 0])


def sampler(root, starts, records, path):
    """Each 7.5 s triplet has one shared gain, fixed across the two channels."""
    excerpts = [("inside", 2), ("inside", 4), ("inside", 6), ("spindle", 3),
                (MOON, 2), (MOON, 3), (MOON, 13), (MOON, 27)]
    n = 2*RATE
    lead = RATE//250
    t = np.arange(lead)[:, None] / lead
    fade = t*t*(3 - 2*t)
    end = np.cos(np.linspace(0, np.pi/2, RATE//50))[:, None]**2
    out = np.zeros((len(excerpts)*15*RATE//2, 2))
    for j, (song, i) in enumerate(excerpts):
        at = starts[song][i]
        if int(records[song, at]["pickup"].get("lead", 0)) != lead:
            raise ValueError("sampler requires R110 captures")

        def get(kind, frames=n):
            return samples(root / song / f"{i}-{kind}.f32", frames)

        group = np.array([np.vstack((get("before", lead)*fade, get("through"))),
                          np.vstack((np.zeros((lead, 2)), get("immediate"))),
                          np.vstack((get("lead", lead), get("pickup")))])
        gain = min(12., .82 / max(1e-6, np.abs(group).max()))
        print(f"triplet {7.5*j:g} s {song} {at:.6f} s gain {gain:.6f}")
        for k, x in enumerate(group):
            pos = (3*j + k)*5*RATE//2 + RATE//10 - lead
            x[-len(end):] *= end
            out[pos:pos+len(x)] = x*gain
    pcm = np.rint(out*2**23).astype("<i4").view("u1").reshape(-1, 4)[:, :3]
    with path.open("xb") as f, wave.open(f, "wb") as wav:
        wav.setparams((2, 3, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(pcm.tobytes())


def main(root, audition=None):
    starts = positions()
    records = dict(item for name, ts in starts.items() for item in read(root, name, ts))
    print(f"Validated {len(records)} positions, {RATE} Hz stereo. zero = exact zero, NA = undefined.")
    nonzero = {k: v for k, v in records.items() if k[1] > 0}
    summary("Moonlight sections", {k: v for k, v in nonzero.items() if k[0] == MOON and k[1] < 409.25})
    for song in ("inside", "touch", "spindle"):
        summary(song, {k: v for k, v in nonzero.items() if k[0] == song})
    summary("All except origins", nonzero)
    summary("All including origins", records)
    joins = [p["pickup"]["join"] for p in nonzero.values() if "join" in p["pickup"]]
    if joins:
        if len(joins) != len(nonzero):
            raise ValueError("mixed capture versions")
        print(f"Max absolute difference of first differences at {len(joins)} joins: {max(joins):.9f}")
    if audition:
        sampler(root, starts, records, audition)
    print("\nPer position, mode order immediate/pickup. State after 10 ms.")
    for (song, seconds), pair in records.items():
        print(f"{song} {seconds:.12f} s")
        for mode, r in pair.items():
            print(f"  {mode} prep_ms={r['prep_ms']} first_ms={r['first_ms']} held/latched",
                  r["held"], r["latched"], "cc64/66/67", r["cc64"], r["cc66"], r["cc67"])
        for w in WINDOWS:
            a, b = (pair[m][w] for m in MODES)
            print(f"  {w[0]}..{w[1]} ms ref_dBFS", level(a["ref_rms"]),
                  "test_dBFS", *(level(z["test_rms"]) for z in (a, b)),
                  "error_dBFS", *(level(z["error_rms"]) for z in (a, b)),
                  "relative_dB", *(level(z["relative"]) for z in (a, b)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="directory containing the four CSVs and .f32 folders")
    parser.add_argument("--sampler", type=Path, help="new PCM24 WAV, continuous/immediate/pickup")
    args = parser.parse_args()
    main(args.root, args.sampler)
