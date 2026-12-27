"""R38c. Align native state audits with the independent scalar force histories."""
import argparse
import csv
from pathlib import Path
import time

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical
from . import capture, variants
from .. import trial, analyze as ref

CONTROL = (*ref.IDENTITY, "frames", "dt", "mass", "speed", "K", "power", "alpha", "initial")
GATES = dict(ref.GATES, actual=ref.GATES["residual"], rounded=ref.GATES["residual"],
             projection=ref.GATES["dx"], gap=0.)
FIELDS = (*GATES, "iterations", "min_cs", "force", "impulse", "bounce", "contacts", "total", "wire_work",
          "felt_work", "active", "first", "last", "potential", "free_gain", "first_diff", "last_diff",
          "force_abs", "peak_rel", "impulse_rel", "bounce_abs", "area_l1")


def validate(r, f):
    if not np.isfinite(f).all() or not all(np.isfinite(v) for v in r.values()):
        raise ValueError("Non-finite energy, strike or force")
    pos = np.flatnonzero(f > 0)
    if (not len(pos) or len(f) != r["frames"] or not 0 <= r["first"] <= r["last"] < r["active"] <= len(f)
            or pos[0] != r["first"] or pos[-1] != r["last"]
            or 1 + np.count_nonzero(np.diff(pos) > 1) != r["contacts"]):
        raise ValueError("Inconsistent contact")
    if (f.min() < 0 or f.max() != r["force"] or f.max() > 950 or np.count_nonzero(f >= 950) != r["limited"]
            or r["min_cs"] <= 0 or not 1 <= r["iterations"] <= 12):
        raise ValueError("Invalid boundary conditions")
    if (abs(f.sum() * r["dt"] - r["impulse"]) > 1.e-11 or
            abs(r["impulse"] / (r["mass"] * r["speed"]) - 1 - r["bounce"]) > 1.e-10 or
            abs(1 - r["bounce"] ** 2 - r["wire_work"] - r["felt_work"]) > 1.e-10):
        raise ValueError("Momentum or work disagreement")
    for key in GATES:
        if key == "limited":
            continue
        frame = r[key + "_at"]
        if ((not r[key] and frame != -1) or r[key] < 0 or
                (r[key] > 0 and not 0 <= frame < r["frames"]) or int(frame) != frame):
            raise ValueError("Invalid extrema index")


def compare(row, f, base, force):
    if not all(row[k] == base[k] for k in CONTROL):
        raise ValueError("Different physical inputs")
    validate(row, f)
    if len(force) != len(f):
        raise ValueError("Incomplete reference")
    delta = np.abs(f - force)
    return dict(row, first_diff=row["first"]-base["first"], last_diff=row["last"]-base["last"],
                changed_runs=row["contacts"] != base["contacts"], lost=base["last"] >= row["active"],
                force_abs=float(delta.max()), peak_rel=abs(row["force"]/base["force"]-1.),
                impulse_rel=abs(row["impulse"]/base["impulse"]-1.),
                bounce_abs=abs(row["bounce"]-base["bounce"]), area_l1=float(delta.sum()/force.sum()))


def read(folder, width, controls, reference):
    rows, pos = [], 0
    history = np.memmap(folder / f"{width}.f64", dtype="<f8", mode="r")
    with (folder / f"{width}.csv").open(newline="", encoding="ascii") as stream:
        for raw, base in zip(csv.DictReader(stream), controls, strict=True):
            row = {k: float(v) for k, v in raw.items()}
            stop = pos + int(base["frames"])
            rows.append(compare(row, history[pos:stop], base, reference[pos:stop]))
            pos = stop
    if len(rows) != 3432 or pos != len(history) or pos != len(reference):
        raise ValueError("Incomplete trial or extra bytes")
    return rows


def summarize(rows):
    stats, where, failed = {}, {}, {}
    for field in FIELDS:
        stats[field] = ref.stats([r[field] for r in rows])
        worst = max(rows, key=lambda r: r[field])
        where[field] = [worst[k] for k in ref.IDENTITY] + [worst.get(field + "_at")]
        if field in GATES:
            failed[field] = sum(r[field] > GATES[field] for r in rows)
    diagnostics = (stats["area_l1"]["p95"] <= .001 and stats["area_l1"]["max"] <= .01
                   and stats["bounce_abs"]["max"] <= .01 and not failed["limited"]
                   and not any(r["lost"] or r["gap"] > 0. for r in rows))
    return dict(n=len(rows), stats=stats, worst=where, violations=failed,
                failed=sum(any(r[k] > bound for k, bound in GATES.items()) for r in rows),
                solver_failed=sum(any(r[k] > bound for k, bound in ref.GATES.items()) for r in rows),
                changed_runs=sum(r["changed_runs"] for r in rows),
                delta_earlier=sum(r["first_diff"] < 0 for r in rows),
                missed_late=sum(r["lost"] for r in rows),
                retired_gain=sum(r["free_gain"] > 0 for r in rows),
                diagnostics=diagnostics)


def run(folder, target, reference):
    start, now = time.monotonic(), ledger.timestamp()
    history = trial.verified(reference)
    summary = {}
    for name in variants.MODELS[1:]:
        native = capture.verify(folder, target, name)
        controls, _ = ref.read(reference, name)
        pressure = np.memmap(trial.output_files(reference, name)[1], dtype="<f8", mode="r")
        widths = {}
        for width in capture.WIDTHS:
            rows = read(target / name, width, controls, pressure)
            widths[width] = dict(all=summarize(rows),
                                 rate={str(r): summarize([k for k in rows if k["rate"] == r]) for r in trial.RATES},
                                 hash=canonical(rows))
            x = widths[width]["all"]
            print(name, width, x["failed"], x["violations"], x["stats"]["area_l1"], x["diagnostics"], flush=True)
        if native != capture.verify(folder, target, name):
            raise ValueError("Native measurements changed")
        summary[name] = dict(widths=widths, native=native)
    if history != trial.verified(reference):
        raise ValueError("Reference changed")
    return dict(id="R38c", gates=GATES, summary=summary, reference=history["finish"], start=now,
                elapsed=time.monotonic() - start, analyze=ledger.digest(ref.__file__), script=ledger.digest(__file__))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    ledger.write_new(a.out, run(a.folder, a.target, a.reference))
