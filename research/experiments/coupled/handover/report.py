"""R38g. Replay coordinate conversion, leaving actual instrument outputs unchanged."""

import argparse
import csv
import math
import time
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from ..precision import capture
from . import isolate, rounding


def split(data, rows):
    if not np.isfinite(data).all():
        raise ValueError("Non-finite capture")
    cursor = 0
    for serial, r in enumerate(rows):
        if r["handoff"] == -1:
            if r["switch_energy"] != 0 or r["switch_x"] != 0:
                raise ValueError("Unlogged transfer")
            continue
        tag, frame, e0, count = data[cursor : cursor + 4]
        if (
            tag != serial
            or frame != r["handoff"]
            or frame != r["active"]
            or not 0 < frame < r["frames"]
            or e0 != r["initial"]
            or e0 <= 0
            or count != int(count)
            or not 0 < count <= 4096
        ):
            raise ValueError("Mismatched capture")
        cursor += 4
        n = int(count)
        state = data[cursor : cursor + 4 * n].reshape(n, 4)
        if not (state[:, 2] > 0).all():
            raise ValueError("Non-positive mass")
        yield serial, r, state
        cursor += 4 * n
    if cursor != len(data):
        raise ValueError("Unexpected capture count")


def measure(index, r, state):
    x, v, m, proj = state.T
    candidates, mismatches = rounding.choices(x, v)
    outcomes = {key: rounding.errors(x, v, m, proj, r["initial"], *pair) for key, pair in candidates.items()}
    control = outcomes["N"]
    diff = (abs(control["energy"] - r["switch_energy"]), abs(control["position"] - r["switch_x"]))
    # Bound error of the original difference of two separately accumulated sums.
    scale = (len(state) + 5) * np.finfo(float).eps * 4
    e = float((m * (x * x + v * v)).sum() * 0.5 / r["initial"])
    p = float(np.abs(x * proj).sum())
    if diff[0] > scale * e or diff[1] > scale * p:
        raise ValueError(("Reconstruction of nearest-float control", index, diff, e, p))
    for key, point in outcomes.items():
        if not all(map(math.isfinite, point.values())):
            raise ValueError("Invalid reconstruction")
        if key != "N" and (point["grows"] or point["energy"] > 0):
            raise ValueError("Unexpected gain")
    fields = ("rate", "key", "vel", "soft", "bright", "v1", "s1", "ms", "rail", "handoff")
    return {
        "id": dict(index=index, **{k: r[k] for k in fields if k in r}),
        "n": len(state),
        "checks": mismatches,
        "delta": diff,
        "methods": outcomes,
    }


def stats(values, records):
    a = np.asarray(values)
    largest = int(np.argmax(np.abs(a)))
    return {
        "min": float(a.min()),
        "median": float(np.median(a)),
        "p95": float(np.percentile(a, 95)),
        "max": float(a.max()),
        "positive": int((a > 0).sum()),
        "negative": int((a < 0).sum()),
        "abs_median": float(np.median(abs(a))),
        "abs_p95": float(np.percentile(abs(a), 95)),
        "extreme": float(a[largest]),
        "at": records[largest]["id"],
    }


def summarize(group, total):
    if not group:
        return {"n": 0, "missing": total}
    selected = {key: [r["methods"][key] for r in group] for key in rounding.LABELS}
    summary = {}
    for key, points in selected.items():
        change = [r["energy"] for r in points]
        diffs = {
            name: stats([p[name] - n[name] for p, n in zip(points, selected["N"], strict=True)], group)
            for name in ("energy", "state", "tangent")
        }
        summary[key] = {
            "metrics": {
                name: stats([p[name] for p in points], group)
                for name in ("position", "energy", "state", "tangent")
            },
            "paired": diffs,
            "gain": sum(z > 1e-8 for z in change),
            "departure": sum(abs(z) > 1e-8 for z in change),
            "moved": sum(abs(z["position"]) > 1e-12 for z in points),
            "growing_modes": sum(z["grows"] for z in points),
        }
    return {
        "n": len(group),
        "missing": total - len(group),
        "modes": sum(r["n"] for r in group),
        "disagreements": {key: sum(r["checks"][key] for r in group) for key in group[0]["checks"]},
        "controls": np.max([r["delta"] for r in group], axis=0).tolist(),
        "methods": summary,
        "sha256": canonical(group),
    }


def analyze(base, kind, width):
    with (base / (width + ".csv")).open(encoding="ascii", newline="") as f:
        rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]
    if len(rows) != (3432 if kind == "static" else 1188):
        raise ValueError("Changed grid")
    data = np.fromfile(base / (width + ".switch"), dtype="<f8")
    group = [measure(*row) for row in split(data, rows)]
    if kind == "static":
        return {"single": summarize(group, len(rows))}
    return {
        key: summarize(
            [r for r in group if (r["id"]["ms"] >= 50) == normal], sum((r["ms"] >= 50) == normal for r in rows)
        )
        for key, normal in (("repeat", True), ("stress", False))
    }


def evaluate(root, target, kind):
    t = time.monotonic()
    result = {}
    for name in isolate.NAMES:
        verified = isolate.verify(root, target, kind, name)
        widths = {w: analyze(target / kind / name, kind, w) for w in capture.WIDTHS}
        if verified != isolate.verify(root, target, kind, name):
            raise ValueError("Changed controls")
        result[name] = {"evidence": verified, "widths": widths}
        print(name, round(time.monotonic() - t, 1), flush=True)
    return {
        "id": "R38g",
        "kind": kind,
        "script": ledger.digest(__file__),
        "rounding": ledger.digest(rounding.__file__),
        "plan": ledger.digest(isolate.PLAN),
        "results": result,
        "elapsed": time.monotonic() - t,
        "host": ledger.environment(),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("kind", choices=isolate.KINDS)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    ledger.write_new(a.out, evaluate(a.root, a.target, a.kind))
