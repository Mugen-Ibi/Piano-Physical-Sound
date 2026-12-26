"""R35a. Verify the force work, continuous-limit errors and timing resolution."""
import argparse
from collections import defaultdict
import csv
import itertools
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np

from research.experiments.material.reference import Material
from research.framework import provenance as ledger, variant
from research.reproduce import canonical

BASE = "28792b5"
PLAN = ledger.ROOT/"docs/rd07/material-plan.md"
HERE = Path(__file__).resolve().parent
NAMES = ("backward", "half", "split", "corrected")
KEYS = (21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108)
SPEEDS = (.15, 1., 4.)
RATES = (44100, 48000, 88200, 96000, 192000)
STRENGTHS = (.1, 1., 10.)
FIELDS = ("restitution", "force", "impulse", "waveform_l1", "frames", "peak_mm", "end_mm")
PRESSURES = ("impact.csv", "pressure.f64", "probe.csv", "sweep.csv")


def code():
    return {p.name: ledger.digest(p) for p in (HERE/"solve.h", HERE/"hammer.h", HERE/"rigid.cpp", HERE.parents[1]/"CMakeLists.txt")}


def capture(directory):
    directory.mkdir(parents=True)
    directory = directory.resolve()
    source = variant.checkout(BASE, directory/"tree")
    args = ["cmake", "-S", str(HERE.parents[1]), "-B", "build", "-DCMAKE_BUILD_TYPE=Release",
            "-DATELIER_MODEL_DIR="+str(directory/"tree/engine")]
    if os.name == "nt":
        args += ["-A", "x64"]
    program = directory/"build"/("Release/rigid_contact.exe" if os.name == "nt" else "rigid_contact")
    commands = [args, ["cmake", "--build", "build", "--config", "Release", "--target", "rigid_contact"]]
    start = time.monotonic()
    inputs = code()
    with (directory/"compiler.log").open("xb") as log:
        for step in commands:
            subprocess.run(step, cwd=directory, check=True, stdout=log, stderr=subprocess.STDOUT)
        for name, options in (("impact.csv", ["pressure.f64"]), ("probe.csv", []),
                              ("sweep.csv", ["--sweep"])):
            with (directory/name).open("xb") as out:
                subprocess.run([str(program), *options], cwd=directory, check=True, stdout=out, stderr=log)
    if code() != inputs:
        raise ValueError("Source changed during the probe")
    ledger.write_new(directory/"native.json", dict(source=source, code=inputs, commands=commands,
                     elapsed=time.monotonic()-start, executable=ledger.build_identity(program),
                     files={n: ledger.digest(directory/n) for n in PRESSURES}, plan=ledger.digest(PLAN)))


def table(path):
    with path.open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            values = {k: float(v) for k, v in row.items()}
            if not np.isfinite(list(values.values())).all():
                raise ValueError("Nonfinite measurement")
            yield values


def verify_path(directory):
    native = json.loads((directory/"native.json").read_bytes())
    if not (native["source"]["commit"] == ledger.git("rev-parse", BASE) and native["code"] == code() and
            ledger.digest(PLAN) == native["plan"] and
            native["files"] == {n: ledger.digest(directory/n) for n in PRESSURES}):
        raise ValueError("Changed protocol or native result")
    return native


def paths(directory):
    """Recompute W in its unreduced form, independently checking the recorded change."""
    summary = {}
    cases = itertools.product(range(4), (1.e-6, .03, 1., 13., 1.e5), STRENGTHS, (1.24, 2.35, 3.05), range(23))
    last = None
    for expected, v in zip(cases, table(directory/"probe.csv"), strict=True):
        scheme, h, eta, p, i = expected
        if tuple(v[k] for k in ("scheme", "h", "eta", "p", "step")) != expected:
            raise ValueError("Unexpected prescribed motion")
        if i == 0:
            last = (0., 0.)
        if last != (v["x0"], v["m0"]):
            raise ValueError("Discontinuous prescribed motion")
        last = v["x1"], v["m1"]

        def potential(x, m):
            s = max(max(0., x)**((p+1)/2), eta*m/(1+eta))
            return 100/(p+1)*(s*s + eta*(s-m)**2)

        change = potential(*last) - potential(v["x0"], v["m0"])
        defect = change - v["force"]*(v["x1"]-v["x0"])
        if (min(v["force"], v["slope"], v["m0"], v["m1"]) < 0 or
                abs(change-v["stored_change"]) > 1.e-10):
            raise ValueError("Inconsistent energy, slope, state or load")
        # Compare the derivative-free secant work with the native step.
        x, y = v["x0"], v["x1"]
        threshold, strength = v["t0"], v["t1"]
        q = (p+1)/2
        d = [max(0., max(z, 0.)**q-threshold) for z in (x, y)]
        work = strength/(p+1)*(d[1]**2 - d[0]**2)
        row = summary.setdefault(NAMES[scheme], dict(steps=0, max_defect=-1.e9, work_error=0.,
                                                    recovery_steps=0, stationary=0))
        row["steps"] += 1
        row["stationary"] += x == y
        row["max_defect"] = max(row["max_defect"], defect)
        row["work_error"] = max(row["work_error"], abs(work-v["force"]*(y-x)))
        if x <= 0 and y <= 0:
            if v["force"] != 0. or v["m1"] > v["m0"]:
                raise ValueError("Force or growing compression in a gap")
            row["recovery_steps"] += 1
    for i, s in zip(range(len(NAMES)), table(directory/"sweep.csv"), strict=True):
        if (s["scheme"] != i or s["cases"] != 87480 or not 0 <= s["early"] <= s["free"] <= s["cases"]):
            raise ValueError("Incomplete monotonicity sweep")
        case = summary[NAMES[i]]
        case["sweep"] = s
        case["within"] = (case["max_defect"] <= 1.e-9 and case["work_error"] <= 1.e-9 and
                          s["negative_step"] < 1.e-9 and s["largest_gain"] <= 1.e-9 and
                          s["elastic_error"] <= 1.e-9 and s["derivative_error"] < 1.e-4)
    return summary


def reference(v):
    return Material(v["mass"], v["K"], v["power"], v["speed"], v["eta"],
                    v["tau"] if v["eta"] else 1., 0. if v["eta"] else v["alpha"])


def distribution(samples):
    y = np.asarray(samples, dtype=float)
    return dict(median=float(np.median(y)), p95=float(np.quantile(y, .95)), worst=float(np.max(y)))


def statistics(members):
    metrics = {k: distribution([m["errors"][k] for m in members]) for k in FIELDS}
    limits = dict(residual=max(m["residual"] for m in members), gain=max(m["energy_gain"] for m in members),
                  iterations=max(int(m["iterations"]) for m in members),
                  mean_steps=sum(m["average"]*m["count"] for m in members)/sum(m["count"] for m in members),
                  saturations=sum(int(m["limited"]) for m in members), min_force=min(m["min_force"] for m in members),
                  peak=max(m["force"] for m in members))
    passed = (limits["residual"] <= 2.e-5 and limits["gain"] <= 1.e-8 and not limits["saturations"]
              and limits["peak"] <= 950. and limits["min_force"] >= 0.)
    return dict(cases=len(members), errors=metrics, limits=limits, within=passed,
                initial_zeros=sum(m["first"] > 0 for m in members),
                latest_first_frame=int(max(m["first"] for m in members)))


def group(trials):
    groups = defaultdict(list)
    for t in trials:
        s = int(t["scheme"])
        name = NAMES[s] if s >= 0 else "old"
        for fs in ("all", str(int(t["rate"])), "low" if t["rate"] <= 48000 else "high"):
            key = (name, "mid" if t["gamma"] == .5 else "end", f'{t["eta"]:g}', fs)
            groups["/".join(key)].append(t)
    return {k: statistics(v) for k, v in groups.items()}


def grid():
    for key, speed, fs in itertools.product(KEYS, SPEEDS, RATES):
        yield key, speed, fs, -1, 0., 1.
        for i, eta, gamma in itertools.product(range(4), STRENGTHS, (.5, 1.)):
            yield key, speed, fs, i, eta, gamma


def check_support(t, series):
    """Use the force support for duration but never time-shift the replay."""
    active = np.flatnonzero(series > 0)
    if (not active.size or active[0] != t["first"] or active[-1] != t["last"] or
            abs(t["duration"] * t["rate"] - (active[-1] - active[0] + 1)) > 1.e-8):
        raise ValueError("Inconsistent contact interval")


def measure(directory):
    started, t0 = ledger.timestamp(), time.monotonic()
    native = verify_path(directory)
    motion = paths(directory)
    cache, tolerances, cases = {}, [], []
    raw = np.fromfile(directory/"pressure.f64", dtype="<f8")
    if not np.isfinite(raw).all():
        raise ValueError("Invalid pressure")
    offset = 0
    for expected, t in zip(grid(), table(directory/"impact.csv"), strict=True):
        if tuple(t[k] for k in ("key", "speed", "rate", "scheme", "eta", "gamma")) != expected:
            raise ValueError("Unexpected trial")
        n = int(t["count"])
        series = raw[offset:offset+n]
        offset += n
        if (len(series) != n or n <= 0 or np.max(series) != t["force"] or np.min(series) != t["min_force"] or
                abs(series.sum()/t["rate"]-t["impulse"]) > 1.e-11 or
                abs(t["impulse"]/(t["mass"]*t["speed"])-1-t["restitution"]) > 1.e-10):
            raise ValueError("Broken force integral")
        check_support(t, series)
        parameters = reference(t)
        if parameters not in cache:
            fine = cache[parameters] = parameters.solve()
            # A second method checks both stiffness extremes and two ends
            # of the power scale independently of implicit collocation.
            if t["key"] in (21, 60, 108) and t["speed"] in (.15, 4.):
                other = parameters.solve(method="DOP853", tolerance=1.e-10)
                tolerances.append({k: abs(x-other.values[k]) for k, x in fine.values.items()})
        ref = cache[parameters]
        t.update(errors=ref.error(t, series), continuous=ref.values)
        cases.append(t)
    if offset != len(raw) or len(cache) != len(KEYS)*len(SPEEDS)*4:
        raise ValueError("Different grid length or trailing samples")
    discrepancy = {k: max(r[k] for r in tolerances) for k in tolerances[0]}
    if (discrepancy["restitution"] > 1.e-6 or discrepancy["force"] > 1.e-3 or
            discrepancy["duration"] > 1.e-8 or discrepancy["peak_mm"] > 1.e-6):
        raise ValueError(f"Numerical reference disagreement {discrepancy}")
    if verify_path(directory) != native:
        raise ValueError("Measurements changed")
    return dict(schema=1, experiment="R35a", native=native, motion=motion, started=started,
                elapsed=time.monotonic()-t0, traces=len(cases), references=len(cache),
                cross_check=dict(conditions=len(tolerances), max_abs=discrepancy),
                code={n: ledger.digest(HERE/n) for n in ("bench.py", "reference.py")},
                environment=ledger.environment(), statistics=group(cases), cases=cases, rows=canonical(cases))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "measure", "digest"))
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.task == "capture":
        capture(a.directory)
    elif a.task == "measure":
        if not a.out:
            p.error("measure requires --out")
        result = measure(a.directory)
        ledger.write_new(a.out, result)
        print(result["traces"], result["references"], result["cross_check"])
    else:
        if not a.out:
            p.error("digest requires --out")
        result = json.loads((a.directory/"result.json").read_bytes())
        if (result["experiment"] != "R35a" or result["native"] != verify_path(a.directory) or
                canonical(result["cases"]) != result["rows"] or group(result["cases"]) != result["statistics"]):
            raise ValueError("Invalid summary")
        result.pop("cases")
        result["original"] = ledger.digest(a.directory/"result.json")
        ledger.write_new(a.out, result)
