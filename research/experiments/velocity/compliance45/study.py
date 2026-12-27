"""R45f. Reuse the R45d panel with two launch twins and a complete factorial ablation."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from research.framework import provenance as p

from .. import recorded_panel as panel
from . import factors as f
from .models import ORDER, SUITE, invariant

require = panel.require
MAIN = (("maps", "P", 8), ("b1", 45, 12))


def residual_level(r):
    return float(f.remaining(r["h2"], r["concentration"]))


def clearance(row):
    actual = row["real"]
    return actual["margin"] + residual_level(actual) - actual["h2"]


def groups(rows, source):
    items = panel.cohort(rows, source, "bass")
    velocities = sorted({r.get("dyn", r["v"]) for r in items})
    for vel in velocities:
        group = [r for r in items if r.get("dyn", r["v"]) == vel]
        require(len({r["key"] for r in group}) == len(group), "Repeated key in subgroup")
        yield vel, sorted(group, key=lambda r: r["key"])


def diagnose(group, clock, detailed):
    result = {"n": len(group), "keys": [r["key"] for r in group]}
    if not group:
        return result
    ref = np.array([residual_level(r["real"]) for r in group])
    x = np.array([[residual_level(r[n][clock]) for n in ORDER] for r in group])
    result.update(
        clearance=f.describe([clearance(r) for r in group]),
        contrasts={},
        models={},
    )
    for label, (v, fixed) in f.effects(x).items():
        s = f.describe(v)
        s["active"] = bool(s["median"] >= 1 and 2 * s["positive"] > len(v))
        if detailed:
            s["settings"] = {ORDER[i]: f.describe(y) for i, y in fixed.items()}
        result["contrasts"][label] = s
    for i, n in enumerate(ORDER):
        result["models"][n] = f.errors(x[:, i], ref, x[:, 0])
    if detailed:
        result["remaining"] = {"real": ref.tolist(), **{n: x[:, i].tolist() for i, n in enumerate(ORDER)}}
        result["endpoints"] = {
            n: panel.metrics.endpoints(panel.metrics.take(group, n, clock)) for n in ("real", *ORDER)
        }
    return result


def explain(diag, spans, checks):
    focus = []
    for clock in panel.CLOCKS:
        for src, v, count in MAIN:
            detail = diag[clock][src][str(v)]["clear"]
            require(detail["n"] == count, "Different reference or subtraction")
            focus.append(detail)
    result = {
        "factors": {label: all(k["contrasts"][label]["active"] for k in focus) for label in f.FACTORS.values()},
        "models": {},
    }
    for n in ORDER:
        symptoms = panel.alerts(spans, n)
        target = all(k["models"][n]["pass"] for k in focus)
        result["models"][n] = {
            "target": target,
            "alerts": symptoms,
            "over": checks[n]["over"],
            "next": bool(target and not symptoms and not checks[n]["over"]),
        }
    return result


def report(root, **inputs):
    rows, initial, end = panel.replay(root, SUITE, invariant, **inputs)
    spans = panel.dynamics_panel(rows, ORDER)
    checks = {n: panel.checks(rows, n) for n in ORDER}
    by_clock = {}
    for clock in panel.CLOCKS:
        subset = by_clock[clock] = {}
        for src in panel.SOURCES:
            values = subset[src] = {}
            for vel, group in groups(rows, src):
                main = any((src, vel) == item[:2] for item in MAIN)
                values[str(vel)] = {
                    "all": diagnose(group, clock, main),
                    "clear": diagnose([r for r in group if clearance(r) >= 10], clock, main),
                }
    return {
        "study": SUITE.study,
        "start": initial,
        "finish": end,
        "order": list(ORDER),
        "analysis": {
            Path(q).relative_to(p.ROOT).as_posix(): p.digest(q)
            for q in (
                __file__,
                f.__file__,
                f.factorial.__file__,
                panel.metrics.__file__,
                panel.contrasts.__file__,
            )
        },
        "fields_db": list(panel.metrics.FIELDS),
        "spans": spans,
        "checks": checks,
        "bass": by_clock,
        "selection": explain(by_clock, spans, checks),
    }


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("root", type=Path)
    a.add_argument("mode", choices=("build", "check", "measure", "replay", "report", "verify"))
    a.add_argument("--weak", type=Path, default=panel.old.R44)
    a.add_argument("--trace", type=Path, default=panel.old.R45)
    a.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    a.add_argument("--parallel", type=int, choices=range(1, 4), default=2)
    args = a.parse_args()
    root = args.root
    inputs = {"weak": args.weak, "trace": args.trace}
    if args.mode == "build":
        SUITE.build_all(root / "engines", args.jobs, args.parallel)
    elif args.mode == "check":
        print(panel.setup(SUITE, root, **inputs)[3]["order"])
    elif args.mode in ("measure", "replay"):
        if args.mode == "measure":
            panel.record(root, SUITE, invariant, args.jobs, **inputs)
        print(panel.replay(root, SUITE, invariant, **inputs)[2])
    else:
        result = report(root, **inputs)
        path = root / "summary.json"
        if args.mode == "verify":
            require(panel.read(path) == result, "Different report")
        else:
            p.write_new(path, result)
        print(result["selection"]["factors"])
        for name, entry in result["selection"]["models"].items():
            print(name, entry["target"], len(entry["alerts"]), entry["over"], entry["next"])
        print(p.digest(path))
