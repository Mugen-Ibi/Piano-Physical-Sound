"""R161. Listen to the whole output independently of an isolated impulse."""

import json
import random
import sys
from pathlib import Path

import numpy as np

from research.experiments.impact154.capture import db, passage, synth, taps
from research.experiments.listening07.blind import RATE, energy, pair, save
from research.framework.native import Engine


def clips(library, cli, parent):
    cases = {
        "steps": passage(cli),
        "spaced": taps(),
        "top": taps((100, 103, 105, 108, 105, 103), 0.29, 111),
        "other": taps((48, 52, 64, 68, 77, 80), 0.21, 90),
    }
    out = {}
    with Engine(library, RATE) as a, Engine(parent, RATE) as b:
        for key, (start, seq) in cases.items():
            base = synth(b, seq, start, 0)
            for m in (0, 1, 2, 3, 0):
                z = synth(a, seq, start, m)
                assert np.array_equal(z, synth(a, seq, start, m, 71))
                assert np.array_equal(base, z) == (not m or key == "other")
                assert abs(z).max() < 0.85
                out[key, m] = z
    return out


def blind(items, folder, seed):
    folder.mkdir()
    rng = random.Random(seed)
    trials = [((key, 0), (key, m)) for key in ("steps", "spaced", "top") for m in (1, 2, 3)]
    trials.extend([(("steps", 0), ("steps", 0)), (("spaced", 0), ("delay", 0))])
    echo = items["spaced", 0].copy()
    echo[4800:] += 0.64 * echo[:-4800].copy()
    items["delay", 0] = echo
    rng.shuffle(trials)
    rows = []
    for i, (a, b) in enumerate(trials, 1):
        if rng.randint(0, 1):
            a, b = b, a
        u, v = items[a], items[b]
        (x, y), g = pair(u, v)
        assert abs(10 * np.log10(energy(x) / energy(y))) < 0.05
        save(folder / f"{i:02}A.wav", x)
        save(folder / f"{i:02}B.wav", y)
        rows.append({"i": i, "A": a, "B": b, "g": g, "diff": db(u - v) - db(u)})
    folder.with_suffix(".json").write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    items = clips(*map(Path, sys.argv[1:4]))
    for j, name in enumerate(sys.argv[4:]):
        blind(items, Path(name), 161323 + 287 * j)
