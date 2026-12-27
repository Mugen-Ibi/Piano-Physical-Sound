"""R44b product dynamics and launch-speed coverage for the full 88-key instrument."""

import argparse
from itertools import product
from pathlib import Path

from .. import grid
from ..law import steps
from . import models


def schedule():
    return [
        *product((steps.PRIMARY,), steps.SOFT, steps.DYNAMICS, models.NAMES),
        *product((44100, 88200, 96000), (0, 127), (100,), models.NAMES),
    ]


def read(root):
    return grid.replay(root / "engines", root / "native", models, schedule())


def originals(root, results, reference):
    """R40c used the same native release test. Compare every shared control."""
    n = 0
    for phase in ("primary", "rates"):
        old, _ = steps.replay(reference / "engines", reference / phase, phase)
        for settings, rows in old.items():
            name = settings[-1]
            if name in ("control", "shift"):
                grid.require(results[settings] == rows, f"Changed dynamics control {settings}")
                n += 1
        if phase == "primary":
            for k in ("control", "shift"):
                grid.require(
                    (root / "native" / (k + ".csv")).read_bytes()
                    == (reference / phase / (k + ".csv")).read_bytes(),
                    "Changed launch control",
                )
    grid.require(n == 30, "Missing controls")
    return n


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    if not a.replay:
        grid.run(a.root / "engines", a.root / "native", models, schedule(), a.jobs)
    values, proof = read(a.root)
    print(
        len(values),
        "conditions,",
        len(values) * steps.COUNT,
        "strikes,",
        sum(v[-1]["pass"] for v in values.values()),
        "pass",
    )
