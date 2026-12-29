"""R41o. Hammer work, contact retirement and relative motion during the R41k reset stress test."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from research.benchmarks.attack.trace41 import collect, study
from research.framework import provenance as p

require = study.require
PLAN = p.ROOT / "docs/rd07/reset-contact-plan.md"
REFERENCE = "3dcec0be9f2d70b297663b9b11eadab0de04a771cc7cddfc08db54ee40b6dabe"
DT = np.float32(1 / 48000)
KEYS = range(21, 109)
REPEATS = 126


def effective_mass(k):
    f = np.float32
    t = f(k - 21) / f(87)
    treble = np.minimum(f(1), np.maximum(f(0), f(k - 62) / f(10)))
    return (f(0.012) + (f(0.0037) - f(0.012)) * t) * (f(1) - f(0.6) * treble)


def transitions(x, k):
    """x[blow, frame, field]. The final blow has no subsequent reset."""
    free, compression, dt, force, xh, vh = (x[:, :, h] for h in (0, 1, 3, 7, 8, 9))
    active = dt > 0
    require(
        x.dtype == np.dtype("<f4")
        and np.all(active[:, 0])
        and not np.any(active[:, 1:] & ~active[:, :-1])
        and np.all(dt[active] == DT)
        and np.all(compression[:, 0] == 0),
        "non-prefix or missing contact",
    )
    mass = effective_mass(k)
    require(
        mass.dtype == np.float32
        and np.all(vh[:, 0] > 0)
        and np.all(force >= 0)
        and np.all(force[~active] == 0),
        "invalid force, initial speed or mass",
    )
    after = vh - dt * force / mass
    tip = xh + dt * after
    mask = active[:, 1:]
    for observed, computed, label in ((vh, after, "velocity"), (xh, tip, "position")):
        require(np.array_equal(observed[:, 1:][mask], computed[:, :-1][mask]), f"{label} recurrence at {k}")
    # End-of-life rows do not report further hammer motion.
    last = active.sum(axis=1) - 1
    end_speed = after[np.arange(len(x)), last].astype(float)
    launch = vh[:, 0].astype(float)
    estimated = launch - free[:, 0].astype(float) / float(DT)
    closing = launch - estimated
    impulse = force.astype(float) * float(DT)
    work = np.sum(impulse * (vh.astype(float) + after.astype(float)) * 0.5, axis=1)
    start = 0.5 * float(mass) * launch**2
    end = 0.5 * float(mass) * end_speed**2
    balance = (start - end) - work
    jump = start[1:] - end[:-1]
    delta_v = end_speed - launch + impulse.sum(axis=1) / float(mass)
    final_positive = np.where(force > 0, np.arange(x.shape[1]), -1).max(axis=1)
    # All entries are transitions FROM the named blow. New variables belong
    # to the next blow even if there is no positive force at its first sample.
    return {
        "calls": last[:-1] + 1,
        "last_positive": final_positive[:-1],
        "live": active[:-1, -1],
        "loaded": force[:-1, -1] > 0,
        "final_force": force[:-1, -1],
        "initial_speed": launch[:-1],
        "final_speed": end_speed[:-1],
        "new_speed": launch[1:],
        "start_J": start[:-1],
        "end_J": end[:-1],
        "new_minus_end_J": jump,
        "impulse_Ns": impulse[:-1].sum(axis=1),
        "work_J": work[:-1],
        "residual_J": balance[:-1],
        "residual_velocity": delta_v[:-1],
        "new_point_speed": estimated[1:],
        "new_relative_speed": closing[1:],
        "new_leaving": estimated[1:] > launch[1:],
        "new_approach": estimated[1:] < -launch[1:],
        "new_first_force": force[1:, 0],
        "new_second_force": force[1:, 1],
    }


def statistics(q):
    n = len(q["calls"])
    v = q["new_speed"]
    u = q["new_point_speed"]
    both = {
        (a, b): int(np.count_nonzero((q["loaded"] == a) & (q["new_approach"] == b)))
        for a in (False, True)
        for b in (False, True)
    }
    require(sum(both.values()) == n, "incomplete classification")
    return {
        "n": n,
        "ratio": float(np.linalg.norm(u) / np.linalg.norm(v)),
        "live": int(q["live"].sum()),
        "loaded": int(q["loaded"].sum()),
        "leaving": int(q["new_leaving"].sum()),
        "approach": int(q["new_approach"].sum()),
        "cross": [[both[x, y] for y in (False, True)] for x in (False, True)],
        "back_work": int(np.count_nonzero(q["work_J"] < 0)),
        "negative_reset": int(np.count_nonzero(q["new_minus_end_J"] < 0)),
        "tip_outward": int(np.count_nonzero(q["final_speed"] < 0)),
        "no_force": int(np.count_nonzero(q["last_positive"] < 0)),
        "actual_steps": int(q["calls"].sum()),
        "max_final_force": float(np.max(q["final_force"])),
        "min_point": float(u.min()),
        "max_point": float(u.max()),
        "max_relative": float(q["new_relative_speed"].max()),
        "totals": {
            k: float(np.sum(q[k])) for k in ("start_J", "end_J", "impulse_Ns", "work_J", "new_minus_end_J")
        },
        "max_abs_error": {k: float(np.max(np.abs(q[k]))) for k in ("residual_J", "residual_velocity")},
    }


def inspect(data):
    details = {}
    totals = {}
    # Slice out the 88 note histories once in row-major order.
    columns = np.ascontiguousarray(data[: study.END, :, :10].transpose(1, 0, 2))
    for i, k in enumerate(KEYS):
        raw = columns[i].reshape(REPEATS + 1, 257, 10)
        row = transitions(raw, k)
        stats = statistics(row)
        require(stats["n"] == REPEATS and stats["loaded"] <= stats["live"], "count mismatch")
        totals[str(k)] = stats
        details[str(k)] = {name: array.tolist() for name, array in row.items()}
    for metric in ("ratio", "loaded", "approach", "back_work", "max_relative"):
        for item in totals.values():
            item["rank_" + metric] = 1 + sum(r[metric] > item[metric] for r in totals.values())
    return details, totals


def stamp(root):
    summary = root / "summary-v2.json"
    require(p.digest(summary) == REFERENCE, "not the R41k control")
    return {
        "schema": 1,
        "source": collect.REV,
        "reference": REFERENCE,
        "widths": study.WIDTHS,
        "observers": {system: p.digest(root / system / "control/observed.bin") for system in collect.PRIOR},
        "scripts": {
            f.relative_to(p.ROOT).as_posix(): p.digest(f)
            for f in (
                PLAN,
                Path(__file__),
                Path(__file__).with_name("test_return_energy.py"),
                Path(study.__file__),
                Path(collect.__file__),
                Path(p.__file__),
            )
        },
    }


def emit(path, record, verify):
    if verify:
        require(record == json.loads(path.read_bytes()), "changed data " + path.name)
    else:
        p.write_new(path, record)
    return p.digest(path)


def run(root, folder, verify):
    t = time.monotonic()
    initial = stamp(root)
    if not verify:
        folder.mkdir(parents=True)
        p.write_new(
            folder / "start.json",
            {"study": "R41o", "spec": initial, "created": p.timestamp(), "environment": p.environment()},
        )
    require(initial == json.loads((folder / "start.json").read_bytes())["spec"], "measurement changed")
    traces = study.read(root)
    files = {}
    groups = {}
    for system, tensor in traces.items():
        for width, trace in zip(study.WIDTHS, tensor, strict=True):
            label = f"{system}-{width}"
            raw, stats = inspect(trace)
            files[label] = emit(folder / (label + ".json"), raw, verify)
            groups[label] = stats
            print(label, "53", stats["53"]["loaded"], stats["53"]["ratio"], stats["53"]["rank_ratio"])
    require(initial == stamp(root), "changed while reading")
    summary = {
        "study": "R41o",
        "inputs": initial,
        "files": files,
        "start": p.digest(folder / "start.json"),
        "groups": groups,
    }
    tag = emit(folder / "summary.json", summary, verify)
    if not verify:
        p.write_new(folder / "finish.json", {"summary": tag, "seconds": time.monotonic() - t})
    require(json.loads((folder / "finish.json").read_bytes())["summary"] == tag, "changed report")
    print(tag)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.root, args.output, args.verify)
