"""Re-measure short wavefronts on a verified development suite at fixed and redetected times."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.listening import performances as matches

from . import concentration as c
from . import features as f
from . import render as v

h, p, require = v.h, v.p, v.require


def inspect(x):
    a = f.metrics(x)
    b = c.response(x)
    return {
        "level": a["level"][:4],
        "faded": a["faded"][:3],
        "power": a["power"][:7],
        "width": [a[k]["width"] for k in ("early", "next", "held")],
        "phase": [a[k]["phat"][0] for k in ("early", "next", "held")],
        "weighted": [a[k]["weighted"][0] for k in ("early", "next", "held")],
        "times": a["onset"]["energyTimes"],
        "T": b["T"],
        "bands": b["full"],
        "snr": b["snr"],
        "sensitivity": b["shift"],
        "early": float(f.db(f.power(x, 0, 20)) - f.db(f.power(x, 30, 100))),
        "reference": float(f.db(f.power(x, 30, 100))),
    }


def one(row, trials, panel):
    perf, wav, events = h.performance(row)
    t = perf.notes[0][0]
    fs, a = h.m.fs.read(wav, seconds=9)
    real, base = row["offsets_ms"]
    ref = v.window(a, fs, t + 0.001 * real)
    data = {}
    for name, (rows, batch, _) in trials.items():
        r = rows[row["id"]]
        require(
            all(r[k] == row[k] for k in ("id", "real", "midi", "velocities", "pedal", "keys")), "Performance"
        )
        require(r["offsets_ms"][0] == real, "Real onset")
        digest, y = batch.performance(*events)
        require(digest == r["synth"], "Changed output")
        anchor = r["offsets_ms"][1]
        fixed = v.window(y, v.RATE, t + 0.001 * base)
        x = inspect(fixed)
        data[name] = {
            "flags": r["flags"],
            "hash": digest,
            "dt": anchor - base,
            "fixed": x,
            "detected": x if base == anchor else inspect(v.window(y, v.RATE, t + 0.001 * anchor)),
        }
    return {
        "id": v.g.key(row),
        "panel": row["id"] in panel,
        "key": row["keys"][0],
        "velocity": row["velocities"][0],
        "flags": row["flags"],
        "times": row["offsets_ms"],
        "real": inspect(ref),
        "versions": data,
    }


def run(root, suite, out, names=None):
    names = suite.names if names is None else names
    require(names[0] == "control" and len(names) == len(set(names)), "Suite")
    trials = {n: matches.selected(root, suite, n) for n in names}
    parent = h.panels()["r32"]["rows"]
    require(list(trials["control"][0].values()) == parent, "Control")
    rows = [r for r in parent if r["style"] == "NO"]
    panel = {r["id"] for r in v.g.selected()}
    require(len(rows) == 90 and len(panel) == 24, "Panel size")
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda row: one(row, trials, panel), rows))
    inputs = {n: trials[n][2] for n in names}
    require(inputs == {n: matches.selected(root, suite, n)[2] for n in names}, "Changed suite")
    scripts = (__file__, v.__file__, c.__file__, f.__file__, matches.__file__, v.g.__file__)
    data = {
        "study": suite.study + "-arrival",
        "inputs": inputs,
        "code": {Path(q).resolve().relative_to(p.ROOT).as_posix(): p.digest(q) for q in scripts},
        "results": results,
    }
    if not out.exists():
        p.write_new(out, data)
    require(h.read(out) == data, "Changed measurements")
    print(p.digest(out))
    return results


def diffs(rows, name, key, clock="detected", absolute=False):
    d = np.asarray([np.subtract(r["versions"][name][clock][key], r["real"][key]) for r in rows])
    return np.abs(d) if absolute else d


def table(rows):
    for vel in "FMP":
        panel = [r for r in rows if r["id"].startswith(vel)]
        print(vel, len(panel), "median absolute errors, dB and ms")
        for n in rows[0]["versions"]:
            a = [np.median(diffs(panel, n, "level", c, True), axis=0)[:2] for c in ("fixed", "detected")]
            b = np.median(diffs(panel, n, "times", absolute=True), axis=0)
            high = np.median(diffs(panel, n, "T", absolute=True))
            offsets = sum(r["versions"][n]["dt"] != 0 for r in panel)
            print(n, np.round(np.r_[a[0], a[1], b, high], 2), offsets)
