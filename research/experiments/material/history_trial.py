"""R36. Validate unilateral collisions, repeated indentation and recovery."""
import argparse
from collections import defaultdict
from dataclasses import asdict
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np

from . import bench
from .published import Hammer
from research.framework import provenance as ledger
from research.reproduce import canonical

HERE = Path(__file__).resolve().parent
PLAN = ledger.ROOT/"docs/rd07/hereditary-plan.md"
SAMPLE = (1, 14, 32, 45, 60, 75, 88)
RAW = ("impact.f64", "motion.f64")
LIMITS = dict(restitution=1.e-6, force=1.e-3, duration=1.e-8, peak_mm=1.e-6)


def code(native):
    paths = ([HERE/p for p in ("solve.h", "hereditary.h", "hereditary.cpp")] +
             [PLAN, HERE.parents[1]/"CMakeLists.txt"] if native else
             [HERE/p for p in ("bench.py", "reference.py", "published.py", "history_trial.py")] +
             [ledger.ROOT/"research/reproduce.py"])
    return {p.relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in paths}


def impacts():
    for n in range(1, 89):
        yield "graded", Hammer.graded(n)
    for n, v in product(SAMPLE, bench.SPEEDS):
        yield "stress", Hammer.graded(n, v)


def grid():
    for cohort, a in impacts():
        for rate, half, gamma in product(bench.RATES, (0, 1), (.5, 1.)):
            yield cohort, a, rate, half, gamma


def strike_rows():
    for group, a, rate, half, gamma in grid():
        yield (a.power, a.f0, a.epsilon, 1./(rate*a.tau), half, rate, a.mass, a.speed, gamma)


def motion_rows():
    # Constant load, near-constant load, unload and gap crossings. Vary
    # force and internal-state time scales independently of the hammer set.
    for p, e, h, m in product((1., 2.35, 3.715, 5.02), (0., .5, .995, .999999),
                              (1.e-6, .02, 1., 8., 20., 1.e5), (0., .7)):
        th = e*m/(1+(1-e)*h)
        tw = e*m/(1+(1-e)*h*.5)
        crossing = (.5*(th+tw))**(1/p)
        for half in (0, 1):
            for x0 in (-.15, 0., .05, crossing, .64, 1.25):
                for x1 in (-.2, 0., .21, crossing, .85, 1.15, x0, x0-1.e-10, x0+1.e-10):
                    for x, y in ((x0, x1), (x1, x0)):
                        yield (p, 100., e, h, half, 0, m, x, y)


def pack(iterator):
    return "".join(" ".join(map(str, (i, *r)))+"\n" for i, r in enumerate(iterator)).encode("ascii")


def programs():
    return {"impact": pack(strike_rows()), "motion": pack(motion_rows())}


def capture(directory):
    directory.mkdir(parents=True)
    directory = directory.resolve()
    files = code(True)
    tools = code(False)
    start, when = time.monotonic(), ledger.timestamp()
    cmake = ["cmake", "-S", str(HERE.parents[1]), "-B", "build", "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt":
        cmake += ["-A", "x64"]
    exe = directory/"build"/("Release/hereditary.exe" if os.name == "nt" else "hereditary")
    jobs = [cmake, ["cmake", "--build", "build", "--config", "Release", "--target", "hereditary"]]
    commands, sizes = programs(), {}
    with (directory/"compiler.log").open("xb") as log:
        for cmd in jobs:
            subprocess.run(cmd, cwd=directory, stdout=log, stderr=subprocess.STDOUT, check=True)
        for name, data in commands.items():
            with (directory/(name+".txt")).open("xb") as stream:
                stream.write(data)
            answer = subprocess.check_output([str(exe), name+".f64"], cwd=directory, input=data, stderr=log)
            sizes[name] = int(answer)
            if sizes[name] != data.count(b"\n"):
                raise ValueError("Short replay")
    if files != code(True) or tools != code(False):
        raise ValueError("Code changed during capture")
    ledger.write_new(directory/"native.json", dict(schema=1, files=files, tools=tools, started=when,
                     seconds=time.monotonic()-start, build=jobs, program=ledger.build_identity(exe), sizes=sizes,
                     input_sha256={n: ledger.digest(directory/(n+".txt")) for n in commands},
                     outputs={n: ledger.digest(directory/n) for n in RAW}))


def verify(directory):
    native = json.loads((directory/"native.json").read_bytes())
    if (native["files"] != code(True) or native["outputs"] != {n: ledger.digest(directory/n) for n in RAW}):
        raise ValueError("Materials, protocol or executable output changed")
    for name, data in programs().items():
        f = directory/(name+".txt")
        if f.read_bytes() != data or ledger.digest(f) != native["input_sha256"][name]:
            raise ValueError("Inputs differ")
    return native


def read(path, columns):
    data = np.fromfile(path, dtype="<f8").reshape(-1, columns)
    if not len(data) or not np.isfinite(data).all():
        raise ValueError("Invalid force history")
    return data

def motion(path):
    args = np.asarray(list(motion_rows()))
    data = read(path, 7)
    if len(data) != len(args) or not np.array_equal(data[:, 0], np.arange(len(args))):
        raise ValueError("Motions missing or out of order")
    p, k, e, h, half, _, m, x, y = args.T
    _, f, slope, state, old, new, gap = data.T
    w = h * (1.-.5*half)
    a, b = (1+(1-e)*w)/(1+w), e*m/(1+w)
    limit = b/a

    def potential(t):
        # Independent potential differences, without division by dx.
        u = np.maximum(t, limit**(1/p))
        return k*(a*u**(p+1)/(p+1)-b*u)

    def value(t):
        return k*np.maximum(0., a*np.maximum(0., t)**p-b)

    def energy(t, r):
        z = np.maximum(t, (e*r)**(1/p))
        return k*((z**(p+1)+e*p*r**(1+1/p))/(p+1)-e*r*z)

    lo, hi = value(np.minimum(x, y)), value(np.maximum(x, y))
    impulse = f*(y-x)
    width = 2.e-6
    smooth = (abs(y-x) > .01) & (abs(y-gap) > 4*width)
    central = ((potential(y+width)-potential(x))/np.where(smooth, y+width-x, 1.) -
               (potential(y-width)-potential(x))/np.where(smooth, y-width-x, 1.))/(2*width)
    error = (abs(central-slope)/(1+slope))[smooth]
    target = np.maximum((m+h*np.maximum(0., y)**p)/(1+h), m/(1+(1-e)*h))
    end_load = np.maximum(0., y)**p-e*state
    violations = {
        "negative": max(0., -min(map(np.min, (f, slope, state, old, new)))),
        "symmetry": np.max(abs(f[::2]-f[1::2])),
        "envelope": max(0., np.max(lo-f), np.max(f-hi)),
        "work": np.max(abs(impulse-(potential(y)-potential(x)))),
        "energy": max(np.max(abs(new-energy(y, state))), np.max(abs(old-energy(x, m)))),
        "memory": np.max(abs(state-target)),
        "defect": max(0., np.max(new-old-impulse))}
    cases = []
    for mark in (0, 1):
        hit = half == mark
        cases.append(dict(half=mark, count=int(hit.sum()),
                          zero_with_load=int((hit & (f == 0) & (end_load > 1.e-12)).sum()),
                          nonzero_after_release=int((hit & (f > 1.e-10) & (end_load <= 0.)).sum())))
    return dict(maxima={k: float(v) for k, v in violations.items()}, derivative=float(error.max()),
                derivative_cases=len(error), observations=cases,
                within=bool(max(violations.values()) < 1.e-9 and error.max() < 1.e-4))

def collision(data, args, ref):
    cohort, d, rate, half, gamma = args
    _, frame, x, v, m, f, residual, it, limited, energy, end_load, _ = data.T
    if (not np.array_equal(frame, np.arange(len(x))) or np.min(m) < 0 or np.min(it) < 1 or
            np.max(it) > 12 or x[-1] > 0 or v[-1] >= 0 or np.any((x[:-1] <= 0) & (v[:-1] < 0))):
        raise ValueError("Truncated or invalid collision")
    support = np.flatnonzero(f > 0)
    if not len(support):
        raise ValueError("Empty force")
    first, last = map(int, (support[0], support[-1]))
    dx = np.diff(x, prepend=0.)
    dv = np.diff(v, prepend=d.speed)
    old = v-dv
    err = dx-1000/rate*(old+gamma*dv)
    h = 1./(rate*d.tau)
    prev = np.r_[0., m[:-1]]
    s = np.maximum(x, 0.)**d.power
    z = np.maximum(x, (d.epsilon*m)**(1./d.power))
    expected = d.f0*((z**(d.power+1)+d.epsilon*d.power*m**(1+1/d.power))/(d.power+1)-d.epsilon*m*z)
    if (np.max(abs(dv+f/(d.mass*rate))) > 1.e-12 or np.max(abs(err)) > 1.e-12 or
            np.max(abs(m-np.maximum((prev+h*s)/(1+h), prev/(1+(1-d.epsilon)*h)))) > 1.e-10 or
            np.max(abs(s-d.epsilon*m-end_load)) > 1.e-10 or np.max(abs(expected-energy)) > 1.e-8):
        raise ValueError("Kinematics, force or energy mismatch")
    start = 500*d.mass*d.speed**2
    extra = 1000*(gamma-.5)*f**2/(d.mass*rate**2)
    kinetic = 500*d.mass*v**2
    work = f*dx-np.diff(energy, prepend=0.)
    gain = np.diff(kinetic+energy, prepend=start)
    if np.max(abs(gain+work+extra-err*f))/start > 1.e-10:
        raise ValueError("Impact work does not close")
    signed = np.flatnonzero(end_load > 0)
    t = dict(group=cohort, key=d.number+20, speed=d.speed, rate=rate, scheme=int(half), gamma=gamma,
             count=len(x), first=first, last=last, force=float(max(f)), min_force=float(min(f)),
             residual=float(max(abs(residual))), energy_gain=float(max(0., max(gain))/start),
             defect=float(max(0., -min(work))/start), position_work=float(max(abs(err*f))/start),
             saturation=int(sum(limited)), limited=int(sum(limited)), average=float(it.mean()),
             iterations=int(max(it)), peak_mm=float(max(x)), end_mm=float(x[last]),
             duration=(last-first+1)/rate, impulse=float(sum(f)/rate), restitution=float(-v[-1]/d.speed),
             late_state=int(signed[-1]) if len(signed) else -1,
             recontact=int(np.sum(np.diff((f > 0).astype(int)) == 1)) - int(first > 0),
             zero_with_load=int(((f == 0) & (end_load > 1.e-12)).sum()),
             solver_loss=float(extra.sum()/start), material_loss=float(work.sum()/start),
             end_energy=float(energy[-1]/start), continuous=ref.values)
    bench.check_support(t, f)
    t["errors"] = ref.error(t, f)
    exact = ref.averaged_force(rate, max(len(f), int(np.ceil(ref.values["duration"]*rate))+1))
    calculated = np.pad(f, (0, len(exact)-len(f)))
    t["errors"]["waveform_l2"] = float(np.linalg.norm(exact-calculated)/np.linalg.norm(exact))
    return t

def group(rows):
    by = defaultdict(list)
    for t in rows:
        for hz in ("all", str(t["rate"]), "low" if t["rate"] <= 48000 else "high"):
            by["/".join([t["group"], "half" if t["scheme"] else "backward",
                         "mid" if t["gamma"] == .5 else "end", hz])].append(t)
    result = {}
    for key, trials in by.items():
        data = bench.statistics(trials)
        data["errors"]["waveform_l2"] = bench.distribution([t["errors"]["waveform_l2"] for t in trials])
        for label in ("material_loss", "solver_loss", "end_energy", "position_work", "defect", "force",
                      "restitution", "duration", "peak_mm", "first"):
            data[label] = bench.distribution([t[label] for t in trials])
        data["recontact"] = sum(t["recontact"] for t in trials)
        data["zero_with_load"] = sum(t["zero_with_load"] for t in trials)
        data["within"] = data["within"] and data["defect"]["worst"] <= 1.e-8
        result[key] = data
    return result


def measure(directory):
    start, when, tools = time.monotonic(), ledger.timestamp(), code(False)
    native = verify(directory)
    raw = read(directory/"impact.f64", 12)
    trials = np.split(raw, 1+np.flatnonzero(np.diff(raw[:, 0])))
    motion_result = motion(directory/"motion.f64")
    references, checks, output = {}, [], []
    for idx, (rows, args) in enumerate(zip(trials, grid(), strict=True)):
        cohort, d, rate, half, gamma = args
        if not np.all(rows[:, 0] == idx):
            raise ValueError("Missing impact or corrupted order")
        if d not in references:
            ref = references[d] = d.solve()
            if d.number in SAMPLE:
                check = d.solve(check=True)
                diff = {k: abs(check.values[k]-v) for k, v in ref.values.items()}
                checks.append(dict(group=cohort, key=d.number+20, speed=d.speed, max_abs=diff))
                if any(diff[k] > eps for k, eps in LIMITS.items()):
                    raise ValueError(f"Reference disagreement {checks[-1]}")
        output.append(collision(rows, args, references[d]))
    if (tools != code(False) or verify(directory) != native or len(output) != 2180 or len(checks) != 28
            or len(references) != 109 or len(raw) != sum(t["count"] for t in output)):
        raise ValueError("Measurement identities or grid differ")
    return dict(schema=1, experiment="R36a", native=native, tools=tools, started=when, seconds=time.monotonic()-start,
                host=ledger.environment(), checks=checks, trials=len(output), motion=motion_result,
                continuous=[dict(hammer=asdict(d), values=r.values) for d, r in references.items()],
                statistics=group(output), cases=output, digest=canonical(output))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "measure", "digest"))
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.task == "capture":
        capture(a.directory)
    elif a.out is None:
        p.error("Expected output file")
    elif a.task == "measure":
        result = measure(a.directory)
        ledger.write_new(a.out, result)
        print(result["trials"], len(result["checks"]), result["motion"])
    else:
        base = a.directory/"result.json"
        result = json.loads(base.read_bytes())
        if (verify(a.directory) != result["native"] or result["tools"] != code(False) or
                result["digest"] != canonical(result["cases"]) or result["statistics"] != group(result["cases"])):
            raise ValueError("History trials changed")
        result.pop("cases")
        result.update(original=ledger.digest(base))
        ledger.write_new(a.out, result)
