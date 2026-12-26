"""R38a. Audit stored reaction histories and compare fixed-duration strikes."""

import argparse
import csv
from pathlib import Path
import time

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical
from . import trial

IDENTITY = ("rate", "key", "vel", "soft", "bright")
CONTROL = (*IDENTITY, "frames", "partials", "dt", "mass", "speed", "K", "power", "alpha", "tau", "initial")
GATES = dict(
    hammer_error=1.0e-8,
    wire_error=1.0e-8,
    felt_error=1.0e-8,
    work_error=1.0e-8,
    step=1.0e-8,
    rise=1.0e-8,
    residual=2.0e-5,
    dx=1.0e-12,
    limited=0,
)
FIELDS = (
    *GATES,
    "iterations",
    "mean_iter",
    "min_cs",
    "max_cs",
    "force",
    "impulse",
    "bounce",
    "contacts",
    "peak",
    "end",
    "memory",
    "potential",
    "total",
    "wire",
    "wire_work",
    "felt_work",
    "hammer_work",
    "wire_loss",
    "felt_loss",
    "closure",
    "first",
    "last",
    "count",
)


def stats(values):
    x = np.asarray(values, float)
    if x.ndim != 1 or not x.size or not np.isfinite(x).all():
        raise ValueError("Empty, non-scalar, or invalid metric")
    low, med, p95, high = np.quantile(x, [0.0, 0.5, 0.95, 1.0])
    return dict(min=float(low), median=float(med), p95=float(p95), max=float(high))


def validate(r, wave):
    if not np.isfinite(wave).all() or not all(np.isfinite(v) for v in r.values()):
        raise ValueError("Non-finite strike")
    dt = r["dt"]
    f = np.flatnonzero(wave > 0)
    if not len(f) or len(wave) != r["frames"] or r["frames"] != int(np.float32(0.025) / np.float32(dt)):
        raise ValueError("Invalid reaction or length")
    if (
        f[0] != r["first"]
        or f[-1] != r["last"]
        or len(f) != r["count"]
        or 1 + int(np.count_nonzero(np.diff(f) > 1)) != r["contacts"]
    ):
        raise ValueError("Contact runs disagree")
    if (
        wave.min() < 0
        or wave.max() != r["force"]
        or wave.max() > 950
        or np.count_nonzero(wave >= 950) != r["limited"]
        or not 0 < r["min_cs"] <= r["max_cs"]
        or not 1 <= r["iterations"] <= 12
    ):
        raise ValueError("Force, iterations or compliance out of bounds")
    if (
        abs(wave.sum() * dt - r["impulse"]) > 1.0e-11
        or abs(r["initial"] - 0.5 * r["mass"] * r["speed"] ** 2) > 1.0e-14
        or abs(r["impulse"] / (r["mass"] * r["speed"]) - 1 - r["bounce"]) > 1.0e-10
    ):
        raise ValueError("Incident energy or momentum imbalance")
    r["wire_loss"] = r["wire_work"] - r["wire"]
    r["felt_loss"] = r["felt_work"] - r["potential"]
    r["closure"] = abs(r["wire_loss"] + r["felt_loss"] + r["total"] - 1)
    if (
        abs(r["wire"] + r["potential"] + r["bounce"] ** 2 - r["total"]) > 1.0e-10
        or abs(r["wire_work"] + r["felt_work"] - r["hammer_work"]) > 1.0e-10
        or r["closure"] > 1.0e-10
    ):
        raise ValueError("Work accounting imbalance")


def averaged_difference(wave, dt, ref, step):
    # Downproject the finer piecewise-constant force by exact interval
    # integration. Extend the missing boundary time by zero, keep tail area.
    n = max(len(wave), int(np.ceil(len(ref) * step / dt)))
    t = np.arange(n + 1) * dt
    integral = np.interp(t, np.arange(len(ref) + 1) * step, np.r_[0.0, np.cumsum(ref) * step])
    delta = np.pad(wave, (0, n - len(wave))) * dt - np.diff(integral)
    return float(np.abs(delta).sum() / integral[-1])


def summarize(rows):
    dist, violations, maxima = {}, {}, {}
    for name in FIELDS:
        dist[name] = stats([r[name] for r in rows])
        if name in GATES:
            violations[name] = sum(r[name] > GATES[name] for r in rows)
            worst = max(rows, key=lambda r: r[name])
            maxima[name] = [worst[k] for k in IDENTITY]
    return dict(
        n=len(rows),
        limits=GATES,
        violations=violations,
        at=maxima,
        failed=sum(any(r[k] > y for k, y in GATES.items()) for r in rows),
        last_active=sum(r["last"] + 1 == r["frames"] for r in rows),
        positive_end=sum(r["end"] > 0 for r in rows),
        multiple=sum(r["contacts"] > 1 for r in rows),
        above_kinematics=sum(r["total"] > 1.00001 for r in rows),
        stats=dist,
    )


def read(folder, label):
    csv_path, pressure = trial.output_files(folder, label)
    wave = np.memmap(pressure, dtype="<f8", mode="r")
    if wave.nbytes != pressure.stat().st_size:
        raise ValueError("Invalid file size")
    pos, rows, sample = 0, [], {}
    with csv_path.open(newline="", encoding="ascii") as fp:
        for raw, key in zip(csv.DictReader(fp), trial.grid(), strict=True):
            row = {k: float(v) for k, v in raw.items()}
            if key != tuple(row[k] for k in IDENTITY):
                raise ValueError("Wrong or incomplete grid")
            stop = pos + int(row["frames"])
            f = wave[pos:stop]
            validate(row, f)
            pos = stop
            rows.append(row)
            if key[1] in trial.NOTES and key[2] in (1, 76, 127) and key[4] == 1.0:
                sample[key] = row, np.asarray(f)
    if pos != len(wave) or len(rows) != 3432 or len(sample) != 330:
        raise ValueError("Incomplete coverage or leftover pressure")
    return rows, sample


def convergence(sample):
    result = {}
    for rate in trial.RATES[:-1]:
        rows = []
        for k, (r, f) in sample.items():
            if k[0] != rate:
                continue
            ref, fine = sample[(trial.RATES[-1], *k[1:])]
            rows.append(
                dict(
                    peak=abs(r["force"] / ref["force"] - 1),
                    impulse=abs(r["impulse"] / ref["impulse"] - 1),
                    bounce=abs(r["bounce"] - ref["bounce"]),
                    partial_change=abs(r["partials"] - ref["partials"]),
                    l1=averaged_difference(f, r["dt"], fine, ref["dt"]),
                )
            )
        result[str(rate)] = {k: stats([r[k] for r in rows]) for k in rows[0]}
        result[str(rate)]["n"] = len(rows)
    return result


def analyze(folder):
    start, stamp = time.monotonic(), ledger.timestamp()
    native = trial.verified(folder)
    outcomes = {}
    control = None
    for label in trial.LABELS:
        rows, sample = read(folder, label)
        inputs = canonical([[r[k] for k in CONTROL] for r in rows])
        if control is not None and control != inputs:
            raise ValueError("Paired conditions changed")
        control = inputs
        outcomes[label] = dict(
            all=summarize(rows), static=summarize(rows[:3168]), versus192=convergence(sample), rows=canonical(rows)
        )
    if trial.verified(folder) != native:
        raise ValueError("Source or measurements changed")
    return dict(
        id="R38a",
        model=trial.LAWS,
        trials=3432 * len(outcomes),
        native=native,
        controls=control,
        script=ledger.digest(__file__),
        started=stamp,
        elapsed=time.monotonic() - start,
        outcomes=outcomes,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    report = analyze(args.folder)
    ledger.write_new(args.out, report)
    for name, value in report["outcomes"].items():
        print(name, value["all"]["failed"], value["all"]["violations"], value["all"]["last_active"])
