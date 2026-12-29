"""R61. Compare individual wire contacts on the fixed R48 development repeats."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.strike48 import cohort as c
from research.framework import pcm, render
from research.framework.provenance import digest


def variations(analysis):
    last = np.array(analysis["attacks"][-6:])
    return np.mean(last), np.std(last)


def capture(path, out, workers):
    """Only the 28 exposed repeat gestures. The recorded PCM stays local."""
    panel = [r for r in c.panels()["r32"]["rows"] if r["style"] == "RE"]
    c.require(len(panel) == 28, "Development panel changed")
    out.mkdir(parents=True)
    batch = render.Batch(path, backend="avx2")

    def measure(row):
        perf, wav, gesture = c.performance(row)
        raw_hash, audio = batch.performance(*gesture)
        name = out / (row["id"] + ".npy")
        with name.open("xb") as f:
            np.save(f, audio.astype("<f4"), allow_pickle=False)
        ref = c.m.analyze(wav, perf)
        synth = c.m.analyze_samples(pcm.RATE, audio[: 9 * pcm.RATE], perf)
        result = c.m.compare(perf, ref, synth)
        level, sigma = np.subtract(variations(synth), variations(ref))
        scores = result["delta"] | {"late_level": float(level), "late_scatter": float(sigma)}
        return {
            "id": row["id"],
            "key": row["keys"][0],
            "velocity": row["velocities"][0],
            "pedal": row["pedal"],
            "flags": result["flags"],
            "synth": raw_hash,
            "scores": scores,
        }

    with ThreadPoolExecutor(workers) as pool:
        records = list(pool.map(measure, panel))
    with (out / "data.json").open("x", encoding="utf8") as f:
        json.dump({"dll": digest(path), "render": batch.descriptor, "rows": records}, f, indent=2)


def compare(control, treatment):
    def load(path):
        return json.loads((path / "data.json").read_bytes())["rows"]

    pairs = list(zip(load(control), load(treatment), strict=True))
    c.require(len(pairs) == 28 and all(a["id"] == b["id"] for a, b in pairs), "Incompatible gestures")
    diff = []
    for a, b in pairs:
        def signal(base):
            return np.load(base / (a["id"] + ".npy"), allow_pickle=False).astype(float)

        x, y = signal(control), signal(treatment)
        c.require(np.array_equal(x[: pcm.RATE], y[: pcm.RATE]), "Isolated first strike changed")
        rms = np.sqrt(np.sum((y - x) ** 2) / np.sum(x ** 2))
        diff.append([a["id"], round(20 * np.log10(rms), 5) if rms > 0 else None])

    def panel(pairset):
        # Retain the sign of the change in absolute error. Deltas in
        # last-six dispersion include phase and release, not just attacks.
        totals = {"n": len(pairset)}
        for k in ("rise_mae", "strike_mae", "late_rise", "late_level", "late_scatter",
                  "envelope_mae", "spectrum_mae", "side_mae"):
            old, new = np.array([[abs(row["scores"][k]) for row in pair] for pair in pairset]).T
            totals[k] = [round(float(v), 5) for v in (np.mean(old), np.mean(new), np.mean(new - old))]
            totals[k].extend(int(np.sum(x)) for x in (new < old, new > old))
        return totals

    return {
        "flagged": [a["id"] for a, b in pairs if a["flags"] or b["flags"]],
        "all": panel(pairs),
        "medium_loud": panel([(a, b) for a, b in pairs if a["velocity"] >= 60]),
        "quiet": panel([(a, b) for a, b in pairs if a["velocity"] < 60]),
        "down": panel([(a, b) for a, b in pairs if a["pedal"]]),
        "up": panel([(a, b) for a, b in pairs if not a["pedal"]]),
        "difference_db": diff,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("library", nargs="?", type=Path)
    parser.add_argument("--against", type=Path)
    parser.add_argument("-j", type=int, default=3)
    args = parser.parse_args()
    if args.library:
        capture(args.library.resolve(strict=True), args.output, args.j)
    if args.against:
        print(json.dumps(compare(args.against, args.output), indent=2))
