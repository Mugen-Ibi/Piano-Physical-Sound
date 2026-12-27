"""R44b. Batch synthesis for the frozen, unshifted development cohort."""

import argparse
from pathlib import Path

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import compare, observations
from ..law import audio as prior
from . import models


def inputs(engines):
    events = prior.unshifted(observations.items())
    compare.require(len(events) == len({s[0] for s in events}) == 970, "Changed schedule")
    paths, tags = models.instruments(engines)
    recipe = canonical(events)
    for record in tags.values():
        record.update(input=recipe, controller=ledger.digest(__file__), unshifted=ledger.digest(prior.__file__))
    return paths, tags


def verify(rows, old):
    """Require every R40c control and unmodified launch to reproduce, including the output bytes."""
    for row, previous in zip(rows, old, strict=True):
        compare.require(
            row["control"] == previous["control"]
            and all(
                row.get(k) == previous.get(k)
                for k in ("id", "set", "key", "v", "t", "sha", "mid", "dyn", "ped", "real")
            ),
            "Different reference, event, features or synthesis in " + row["id"],
        )
        compare.require(row["shift"] == row["control"], "Shift changed the unshifted response")
        if row["v"] >= 32:
            compare.require(
                all(row[k] == row["control"] for k in models.NAMES),
                "Medium or strong strike changed in " + row["id"],
            )


def read(root):
    first, done, rows = compare.load(root / "audio", models.ID, models.PLAN, inputs(root / "engines")[1])
    compare.require(first["control"] == "control" and first["names"] == list(models.NAMES), "Changed panel")
    return first, done, rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    a = p.parse_args()
    compare.measure(
        a.root / "audio", models.ID, a.original, models.PLAN, *inputs(a.root / "engines"), jobs=a.jobs
    )
    print(read(a.root)[1])
