"""Independent C ABI sweeps and unshifted invariance for R44b."""

import argparse
from pathlib import Path

from .. import panel
from ..grid import require
from ..law import sweeps
from . import models


def schedule():
    return sweeps.jobs("unshifted") + sweeps.jobs("endpoints")


def read(root):
    return panel.replay(root / "engines", root / "abi", models, schedule())


def originals(data, reference):
    count = 0
    for phase in ("unshifted", "endpoints"):
        rows, _ = sweeps.read(reference / "engines", phase, reference / phase)
        for row in rows:
            key = tuple(row[k] for k in ("soft", "width", "brightness", "key"))
            for label in ("control", "shift"):
                capture = data[key][label]
                expect = row["results"][label]
                require({k: capture[k] for k in expect} == expect, f"C ABI control changed at {key} in {label}")
                count += 1
    require(count == 2 * len(data), "Incomplete historical panel")
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--workers", type=int, choices=range(1, 7), default=3)
    p.add_argument("--replay", action="store_true")
    a = p.parse_args()
    if not a.replay:
        panel.run(a.root / "engines", a.root / "abi", models, schedule(), a.workers)
    data, _ = read(a.root)
    print(len(data), "conditions,", len(data) * len(models.NAMES) * 127, "strikes")
