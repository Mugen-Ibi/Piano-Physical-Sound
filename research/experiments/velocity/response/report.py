"""R42. Compare in-sample level matching, block exclusion and instrument transfer."""

import argparse
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger

from .. import compare, contrasts
from ..law import acoustic_metrics
from . import curves, study

FIELDS = ("level", "bright", "center", "attack", "strike", "decay", "alt", "altBright")


def features(row):
    return [
        row["level"],
        row["bright"],
        row["center"],
        row["attack"],
        row["level"] + row["attack"],
        row["late"] - row["level"],
        row["alt"],
        row["altBright"],
    ]


def response(group, models):
    """All velocity contrasts are made *within* a performance pair."""
    delta = np.array(
        [[np.subtract(features(a[name]), features(b[name])) for name in ("real", *models)] for a, b in group]
    )
    if (
        delta.shape != (len(group), 1 + len(models), len(FIELDS))
        or not np.isfinite(delta).all()
        or tuple(models[:4]) != ("control", "speed", "command", "near")
    ):
        raise ValueError("Incomplete contrast or wrong factor order")
    err = delta[:, 1:, :] - delta[:, :1, :]
    abs_err = np.abs(err)
    # The departure of the repeated-measure contrast from additive offsets.
    all_paths = delta[:, 4, :] - delta[:, 2, :] - delta[:, 3, :] + delta[:, 1, :]
    return {
        "changes": contrasts.med(delta),
        "signed": contrasts.med(err),
        "absolute": contrasts.med(abs_err),
        "closer": (abs_err < abs_err[:, :1]).sum(axis=0).tolist(),
        "worse": (abs_err > abs_err[:, :1]).sum(axis=0).tolist(),
        "interaction": contrasts.med(all_paths),
        "interaction_abs": contrasts.med(abs(all_paths)),
        "max_abs_interaction": np.max(abs(all_paths), axis=0).round(6).tolist(),
    }


def bands(rows, source):
    selected = [r for r in rows if r["set"] == source]
    names = study.USUAL + (("self",) if source == "b1" else ())
    expected = 20 if source == "maps" else 88
    out = {
        "models": names,
        "recorded": len(selected),
        "peak": [max(r[m]["peak"] for r in selected) for m in names],
        "over": [sum(r[m]["peak"] >= 0.999 for r in selected) for m in names],
        "same_as_control": [sum(r[m]["hash"] == r["control"]["hash"] for r in selected) for m in names],
        "changed_input": {m: sum(r["request"][m] != r["v"] for r in selected) for m in selected[0]["request"]},
        "spans": {},
    }
    if source == "b1":
        out["all_steps"] = contrasts.level_steps(selected, names)
        steps = {}
        for name in ("near", "global", "self"):
            grid = np.array(
                [
                    [r["request"][name] for r in sorted(selected, key=lambda s: s["v"]) if r["key"] == k]
                    for k in curves.KEYS
                ]
            )
            diff = np.diff(grid, axis=1)
            steps[name] = {"ties": int((diff == 0).sum()), "reversed": int((diff < 0).sum())}
        out["command_steps"] = steps
    for i, (lo, hi) in enumerate(compare.ENDPOINTS[source]):
        group = contrasts.pairs(selected, lo, hi)
        compare.require(len(group) == expected, "Wrong contrast count")
        sections = {
            k: [p for p in group if left <= p[0]["key"] <= right] for k, (left, right) in compare.BANDS.items()
        }
        if source == "maps":
            sections.update({f"ped{p}": [pair for pair in group if pair[0]["ped"] == p] for p in (0, 1)})
        report = out["spans"][f"{lo}-{hi}"] = {}
        for label, subset in sections.items():
            compare.require(len(subset), "Empty region")
            metrics = contrasts.detail(subset, names)
            start = acoustic_metrics.impulses(subset, names)
            detail = response(subset, names)
            compare.require(
                all(m[:4] == t[:4] for m, t in zip(metrics["absolute"], detail["absolute"], strict=True))
                and np.allclose(
                    np.asarray(start["absolute"]), np.asarray(detail["absolute"])[:, 4], rtol=0, atol=5.1e-7
                ),
                "Inconsistent level comparison",
            )
            report[label] = dict(
                n=len(subset),
                erb=metrics["erb"],
                endpoints_erb=metrics["endpoints_erb"],
                both=metrics["both"],
                both_worse=metrics["both_worse"],
                worst=metrics["worst"],
                wider=metrics["above_limit"],
                strike_worse=start["above_half_db"],
                **detail,
            )
        if i == 0:
            out["flags"] = {
                m: {
                    "level_or_bright": report["all"]["wider"][j],
                    "treble_strike": report["high"]["strike_worse"][j],
                }
                for j, m in enumerate(names)
            }
    return out


def report(root, original):
    start, end, tables, rows = study.read(root, original)
    return {
        "id": "R42",
        "schema": 1,
        "development_only": True,
        "plan": start["plan"],
        "scripts": start["scripts"],
        "analysis": {
            Path(p).name: ledger.digest(p) for p in (__file__, contrasts.__file__, acoustic_metrics.__file__)
        },
        "evidence": end,
        "input": start["events"],
        "original": start["source"]["sha256"],
        "binaries": start["models"],
        "environment": start["environment"],
        "backend": start["abi"],
        "started": start["started"],
        "fields": FIELDS,
        "knots": curves.KNOTS,
        "calibration": curves.describe(tables),
        "curve_identity": start["curves"],
        "paired": {s: bands(rows, s) for s in ("b1", "maps")},
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    result = report(args.root, args.original)
    ledger.write_new(args.out, result)
    for key, group in result["paired"].items():
        print(key, group["flags"])
