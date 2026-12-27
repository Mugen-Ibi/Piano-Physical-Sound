"""Evaluate all matched feature spans and individual paths in R44a."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.framework import factorial
from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import compare, contrasts
from ..response import report as reference
from . import split, study

MEASURES = reference.FIELDS[:5]
ORDER = tuple(i for i in range(len(split.FACTORS)))
require = compare.require


def summary(x, axis=0):
    return {
        "median": np.median(x, axis=axis).round(6).tolist(),
        "magnitude": np.median(abs(x), axis=axis).round(6).tolist(),
        "positive": (x > 0).sum(axis=axis).tolist(),
        "negative": (x < 0).sum(axis=axis).tolist(),
    }


def table(records):
    f = factorial.decompose(records)
    pairs = np.stack(list(f["pair"].values()))
    above = (abs(pairs[:, :, [0, 1, 4]]) > 0.10).sum(axis=1)
    mixed = records[15] - records[3] - records[12] + records[0]
    return {
        "total": summary(f["total"]),
        "single": summary(f["single"], axis=1),
        "share": summary(f["mean"], axis=1),
        "pairs": summary(pairs, axis=1),
        "above": above.tolist(),
        "grouped": summary(mixed),
        "above_grouped": (abs(mixed[:, [0, 1, 4]]) > 0.10).sum(axis=0).tolist(),
    }


def matrix(pairs):
    x = np.asarray(
        [[[reference.features(r[k])[:5] for r in pair] for pair in pairs] for k in ("real", *split.LABELS)]
    )
    require(
        x.shape == (17, len(pairs), 2, 5) and len(pairs) > 0 and np.isfinite(x).all(), "Invalid observations"
    )
    return x


def contrast(pairs, prior):
    x = matrix(pairs)
    spans = x[:, :, 0] - x[:, :, 1]
    signed = spans[1:] - spans[:1]
    absolute = abs(signed)
    difference = absolute - absolute[:1]
    agg = contrasts.detail(pairs, split.LABELS)
    level = np.median(absolute, axis=1)
    widths = table(spans[1:])
    error = table(absolute)
    old = np.array(list(study.ORIGINAL))
    np.testing.assert_allclose(level[old], np.array(prior["absolute"])[:4, :5], rtol=0, atol=5.01e-7)
    require(
        widths["grouped"]["median"] == prior["interaction"][:5]
        and widths["grouped"]["magnitude"] == prior["interaction_abs"][:5],
        "Different R42 interaction",
    )
    for name in ("erb", "both", "both_worse"):
        require([agg[name][i] for i in old] == prior[name][:4], "Inconsistent original bands")
    return {
        "n": len(pairs),
        "signed": np.median(signed, axis=1).round(6).tolist(),
        "absolute": level.round(6).tolist(),
        "change": (level - level[:1]).round(6).tolist(),
        "closer": (difference < 0).sum(axis=1).tolist(),
        "worse": (difference > 0).sum(axis=1).tolist(),
        "above": ((level - level[:1])[:, [0, 1, 4]] > [0.10, 0.10, 0.50]).tolist(),
        "erb": agg["erb"],
        "both": agg["both"],
        "both_worse": agg["both_worse"],
        "strong": table(x[1:, :, 0]),
        "weak": table(x[1:, :, 1]),
        "span": widths,
        "error": error,
    }


def series(rows, source, prior):
    results = {}
    original = prior["paired"][source]
    select = [r for r in rows if r["set"] == source]
    for lo, hi in compare.ENDPOINTS[source]:
        span = f"{lo}-{hi}"
        whole = contrasts.pairs(select, lo, hi)
        result = results[span] = {}
        for band, (a, b) in compare.BANDS.items():
            cases = [p for p in whole if a <= p[0]["key"] <= b]
            target = original["spans"][span][band]
            require(len(cases) == target["n"], "Number of matched observations changed")
            result[band] = contrast(cases, target)
    return {
        "rows": len(select),
        "changed": [sum(r[k]["hash"] != r["m00"]["hash"] for r in select) for k in split.LABELS],
        "over": [sum(r[k]["peak"] >= 0.999 for r in select) for k in split.LABELS],
        "peak": [max(r[k]["peak"] for r in select) for k in split.LABELS],
        "spans": results,
    }


def report(root, old, history):
    start, finish, rows = study.read(root, old, history)
    prior = json.loads((old / "summary.json").read_bytes())
    require(prior["evidence"] == start["plan"]["capture"], "R42 measurements changed")
    require(prior["fields"][:5] == list(MEASURES), "Changed feature order")
    scripts = {
        Path(p).resolve().relative_to(ledger.ROOT).as_posix(): ledger.digest(p)
        for p in (__file__, factorial.__file__, contrasts.__file__, reference.__file__)
    }
    return {
        "id": "R44a",
        "start": start,
        "finish": finish,
        "fields": MEASURES,
        "order": [split.FACTORS[j] + split.FACTORS[i] for i in ORDER for j in ORDER[:i]],
        "validated": ledger.digest(old / "summary.json"),
        "report": scripts,
        "data": {s: series(rows, s, prior) for s in ("b1", "maps")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "old", "history", "output"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    result = report(a.root, a.old, a.history)
    ledger.write_new(a.output, result)
    print(result["id"], canonical(result["data"]))
