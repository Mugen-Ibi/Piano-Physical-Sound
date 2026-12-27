"""R40c paired acoustic measurements. No perceptual test or unseen recordings."""

from collections import Counter
from pathlib import Path

import numpy as np

from research.experiments.velocity import compare, contrasts, field
from research.framework import provenance as ledger
from research.reproduce import canonical

from . import audio, models

R32 = "b7dcc13cd8c328d04d93dd51c23105356958b479221acbeb2c3c7cddcf55eae3"
NAMES = tuple(models.UNSHIFTED)
require = compare.require


def impulses(group, names):
    """0-20 ms absolute level span, before differences or aggregation."""

    def strike(row, k):
        return row[k]["attack"] + row[k]["level"]

    labels = ("real", *names)
    width = np.array([[strike(a, k) - strike(b, k) for k in labels] for a, b in group])
    require(
        width.shape == (len(group), len(labels)) and len(group) and np.isfinite(width).all(),
        "Missing impulse widths",
    )
    error = width[:, 1:] - width[:, :1]
    median = np.median(np.abs(error), axis=0)
    change = median - median[0]
    return {
        "n": len(group),
        "delta": contrasts.med(width),
        "signed": contrasts.med(error),
        "absolute": median.tolist(),
        "increase": change.tolist(),
        "above_half_db": (change > 0.50).tolist(),
        "reversals": (width < 0).sum(axis=0).tolist(),
        "closer_than_control": (abs(error) < abs(error[:, :1])).sum(axis=0).tolist(),
        "further_than_control": (abs(error) > abs(error[:, :1])).sum(axis=0).tolist(),
    }


def synthetic(row, launches, name, ref="control"):
    v = row["v"]
    address = row["key"], 100, 0, v
    before, after = launches[ref][address], launches[name][address]
    changed = before != after
    if not changed:
        require(row[name]["hash"] == row[ref]["hash"], "Changed output despite identical launch")
    return changed


def inspect(rows, names, launches):
    out = {}
    for source, size in (("maps", 20), ("b1", 88)):
        trial = [r for r in rows if r["set"] == source]
        lo, hi = compare.ENDPOINTS[source][0]
        primary = contrasts.pairs(trial, lo, hi)
        require(len(primary) == size, "Wrong strong/weak endpoints")
        spans = {}
        for band, (first, last) in compare.BANDS.items():
            g = [(a, b) for a, b in primary if first <= a["key"] <= last]
            spans[band] = impulses(g, names)
        counts = {}
        for name in names[1:]:
            changed = Counter()
            for r in trial:
                launch = synthetic(r, launches, name)
                signal = r["control"]["hash"] != r[name]["hash"]
                changed[(r["v"], launch, signal)] += 1
            counts[name] = [[v, launch, signal, n] for (v, launch, signal), n in sorted(changed.items())]
        out[source] = {"primary": [lo, hi], "strike": spans, "changes": counts}
    return out


def evaluate(parent, prefix, launches, runs=ledger.RUNS):
    engines = parent / "engines"
    paths, identity = audio.cohort(engines)
    start, end, rows = compare.load(parent / "audio", "R40c", models.PLAN, identity)
    names = start["names"]
    require(names == list(NAMES), "Missing arm")
    dynamic = contrasts.summarize(rows, names)
    windows = inspect(rows, names, launches)
    static = field.study(prefix, engines, paths, Path(runs))
    require(static["baseline"] == R32, "Unmatched R32 baseline")
    pcm = {n: canonical([r[n]["hash"] for r in rows]) for n in names}
    require(len(set(pcm.values())) == len(pcm), "Unintended duplicate")
    holds = {}
    for i, name in enumerate(names[1:], 1):
        tests = []
        for group in ("maps", "b1"):
            if dynamic[group]["holds"][i]:
                tests.append(group + "_span")
            if windows[group]["strike"]["high"]["above_half_db"][i]:
                tests.append(group + "_high_strike")
        for piano, metrics in static["results"][name].items():
            tests.extend(piano + "_" + flag for flag in metrics["hold"])
        holds[name] = tests
    return {
        "script": ledger.digest(__file__),
        "method": ledger.digest(contrasts.__file__),
        "start": start,
        "output": end,
        "audio": pcm,
        "field": static,
        "dynamics": dynamic,
        "absolute_impulse": windows,
        "holds": holds,
    }
