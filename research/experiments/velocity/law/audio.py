"""R40c. Only unshifted, previously exposed R37d development performances."""

import argparse
from pathlib import Path

from research.experiments.velocity import compare
from research.experiments.velocity import observations as obs
from research.framework import provenance as ledger
from research.framework.native import CONTROL
from research.reproduce import canonical

from . import models


def unshifted(sources):
    data = []
    for info, _, t, events in sources:
        # Require the complete schedule, including unrendered note-offs, to
        # be free of soft-pedal shifts. Sustain is a separate control.
        if any(e.kind == CONTROL and e.number == 67 and e.value != 0 for e in events):
            raise ValueError("Separate shifted trial required for " + info["id"])
        data.append((info["id"], t, [(e.frame, e.kind, e.number, e.value) for e in events]))
    return data


def cohort(folder):
    events = unshifted(obs.items())
    if len(events) != 970 or len({e[0] for e in events}) != len(events):
        raise ValueError("Unexpected source")
    paths, ids = models.identities(folder, tuple(models.UNSHIFTED))
    event_hash = canonical(events)
    for item in ids.values():
        item.update(input=event_hash, controller=ledger.digest(__file__))
    return paths, ids


def load(folder, target):
    return compare.load(target, "R40c", models.PLAN, cohort(folder)[1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    a = p.parse_args()
    compare.measure(a.target, "R40c", a.original, models.PLAN, *cohort(a.folder), jobs=a.jobs)
    print(load(a.folder, a.target)[1])
