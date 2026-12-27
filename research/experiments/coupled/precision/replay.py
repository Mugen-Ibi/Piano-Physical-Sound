"""R38f. Independently realign the second-strike traces, including zero-load samples."""

import argparse
import csv
import time
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import analyze as ref
from . import analysis, capture, repeat, variants

COLUMNS = ("key", "v1", "s1", "vel", "soft", "ms", "rail")
FRAMES = 4410
LIMITS = dict(
    analysis.base.GATES, switch_energy=analysis.HANDOFF, entry=0.0, initial_gap=ref.GATES["dx"], absent=0
)
ENERGIES = ("hammer_error", "wire_error", "felt_error", "work_error", "step", "rise", "switch_energy")


def validate(row, events, forces):
    if (
        tuple(row[k] for k in COLUMNS) != events
        or row["rate"] != 44100
        or row["bright"] != 1
        or row["frames"] != FRAMES
        or not 0 < row["active"] <= row["horizon"] <= 2206
        or not all(np.isfinite(x) for x in row.values())
        or len(forces) != FRAMES
        or not np.isfinite(forces).all()
        or row["min_cs"] <= 0
        or not 1 <= row["iterations"] <= 12
    ):
        raise ValueError("Inputs, finite values or contact horizon")
    if (
        forces.min() < 0
        or forces.max() > 950
        or forces.max() != row["force"]
        or (forces >= 950).sum() != row["limited"]
    ):
        raise ValueError("Unmatched load bounds")
    xs = np.flatnonzero(forces > 0)
    if len(xs):
        if (
            xs[0] != row["first"]
            or xs[-1] != row["last"]
            or row["last"] >= row["active"]
            or 1 + np.count_nonzero(np.diff(xs) > 1) != row["contacts"]
        ):
            raise ValueError("Mismatched contacts")
    elif (row["first"], row["last"], row["contacts"]) != (-1, -1, 0):
        raise ValueError("Mismatched absence")
    e, h, s = (row[k] for k in ("initial", "H", "S"))
    if (
        not h > 0
        or s < 0
        or abs(h - 0.5 * row["mass"] * row["speed"] ** 2) > h * 1.0e-12
        or abs(e - (h + s + row["switch_in"])) > e * 1.0e-12
        or abs(forces.sum() * row["dt"] - row["impulse"]) > 1.0e-11
        or abs(row["impulse"] / (row["mass"] * row["speed"]) - 1 - row["bounce"]) > 1.0e-10
        or abs((h / e) * (1 - row["bounce"] ** 2) - row["wire_work"] - row["felt_work"]) > 1.0e-10
    ):
        raise ValueError("Impulse, momentum or hammer work")
    for key in analysis.base.GATES:
        if key == "limited":
            continue
        t = row[key + "_at"]
        if not ((row[key] == 0 and t == -1) or (0 < row[key] and 0 <= t < FRAMES and t == int(t))):
            raise ValueError("Unmatched maximum")
    return dict(
        row,
        entry=abs(row["switch_in"]) / e,
        initial_gap=abs(row["initGap"]),
        absent=int(not len(xs)),
        **{k + "_H": row[k] * e / h for k in ENERGIES},
    )


def rows(root, name, width):
    records, raw = trial_paths(root, name, width)
    loads = np.memmap(raw, mode="r", dtype="<f8")
    expected = repeat.grid()
    if len(loads) != len(expected) * FRAMES:
        raise ValueError("Different trace length")
    with records.open(encoding="ascii", newline="") as f:
        data = [
            validate({k: float(v) for k, v in r.items()}, setting, forces)
            for r, setting, forces in zip(csv.DictReader(f), expected, loads.reshape(-1, FRAMES), strict=True)
        ]
    return data


def trial_paths(root, name, width):
    folder = root / "repeat" / name
    return folder / (width + ".csv"), folder / (width + ".f64")


def violations(record):
    return [k for k, v in LIMITS.items() if record[k] > v]


def summary(group, name):
    failures = {k: sum(r[k] > lim for r in group) for k, lim in LIMITS.items()}
    mask = [bool(violations(r)) for r in group]
    fields = (
        *LIMITS,
        "contacts",
        "force",
        "impulse",
        "bounce",
        "wire_work",
        "felt_work",
        "switch_x",
        "oldH",
        "oldU",
        "S",
        "H",
        "potential",
        "iterations",
        "active",
        "first",
        "last",
        *(k + "_H" for k in ENERGIES),
    )
    stats = {k: ref.stats([r[k] for r in group]) for k in fields}
    maxima = {}
    for k in fields:
        r = max(group, key=lambda y: y[k])
        maxima[k] = [r[i] for i in COLUMNS] + [r.get(k + "_at")]

    def rate(f):
        indices = [i for i, r in enumerate(group) if f(r)]
        return [len(indices), sum(mask[i] for i in indices)]

    by = {
        "ms": {str(t): rate(lambda r, t=t: r["ms"] == t) for t in sorted({int(r["ms"]) for r in group})},
        "rail": {str(t): rate(lambda r, t=t: r["rail"] == t) for t in repeat.RAILS},
        "velocity": {str(v): rate(lambda r, v=v: r["vel"] == v) for v in (1, 8, 127)},
        "tracked": rate(lambda r: r["tracking"] > 0),
        "positive": rate(lambda r: r["oldF"] > 0),
        "silent": rate(lambda r: r["silent"] > 0),
        "large_prior": rate(lambda r: r["S"] > r["H"]),
        "late": rate(lambda r: r["first"] * r["dt"] >= 0.025),
        "multiple": rate(lambda r: r["contacts"] > 1),
        "rebound": rate(lambda r: r["bounce"] > 1),
    }
    return {
        "n": len(group),
        "failed": sum(mask),
        "violations": failures,
        "strata": by,
        "stats": stats,
        "max_at": maxima,
        "transition": analysis.handoff(group, name),
    }


def analyze(root):
    start = time.monotonic()
    stamp = ledger.timestamp()
    result = {}
    for name in variants.MODELS:
        record = repeat.verify(root, name)
        outputs = {}
        for width in capture.WIDTHS:
            data = rows(root, name, width)
            groups = {
                "ordinary": [r for r in data if r["ms"] >= 50],
                "stress": [r for r in data if r["ms"] < 50],
            }
            values = {k: summary(g, name) for k, g in groups.items()}
            outputs[width] = dict(hash=canonical(data), **values)
            print(
                name,
                width,
                [(k, y["failed"], {m: n for m, n in y["violations"].items() if n}) for k, y in values.items()],
                flush=True,
            )
        if repeat.verify(root, name) != record:
            raise ValueError("Changed measurements")
        files = record["result"]["outputs"]
        result[name] = {
            "widths": outputs,
            "native": record,
            "same_loads": len({files["probe_" + w]["files"][w + ".f64"] for w in capture.WIDTHS}) == 1,
            "same_rows": len({v["hash"] for v in outputs.values()}) == 1,
        }
    return {
        "id": "R38f",
        "started": stamp,
        "elapsed": time.monotonic() - start,
        "limits": LIMITS,
        "plan": ledger.digest(repeat.PLAN),
        "script": ledger.digest(__file__),
        "methods": result,
        "algorithm": ledger.digest(analysis.__file__),
        "metrics": ledger.digest(ref.__file__),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    ledger.write_new(a.out, analyze(a.root))
