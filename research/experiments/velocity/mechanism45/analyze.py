"""Recompute the R45a rows and paired decisions from the two native traces."""
from itertools import combinations
import json
import sys

import numpy as np

from research.framework.provenance import digest, write_new
from research.framework.variant import files
from .build import SOURCE, directory, inputs

FRAMES = 11520
KEYS = range(21, 109)
GROUPS = {"low": range(21, 45), "mid": range(45, 76), "high": range(76, 109)}
STEMS = ("wire", "rail", "box", "near")
WINDOWS = {"attack": (0, 20), "body": (20, 200), "0-2": (0, 2), "2-5": (2, 5),
           "5-10": (5, 10), "10-20": (10, 20)}
RECORD = np.dtype([("key", "<f4"), ("command", "<f4"), ("speed", "<f4"),
                   ("trace", "<f4", (FRAMES, 11)), ("out", "<f4", (FRAMES, 2))])


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(folder):
    manifest = json.loads((folder / "manifest.json").read_bytes())
    require(manifest["inputs"] == inputs() and manifest["git"]["commit"] == SOURCE
            and manifest["model"] == folder.name, "identity mismatch")
    require(files(folder / "source/engine") == manifest["engine"], "engine mismatch")
    for name in ("instrument.inc", "force.cpp", "change.patch", "Release/probe.exe"):
        require(digest(folder / name) == manifest["files"][name], f"source or binary mismatch: {name}")
    path = folder / "trace.bin"
    require(manifest["files"]["trace.bin"] == digest(path), "trace digest")
    require(path.stat().st_size == RECORD.itemsize * 176, "record count")
    data = np.memmap(path, dtype=RECORD, mode="r", shape=(88, 2))
    require(np.all(data["key"] == np.array(KEYS)[:, None]) and np.all(data["command"] == [12, 111]),
            "bad key/command order")
    return data


def power(x):
    return float(np.mean(x * x))


def db(p):
    return float(10 * np.log10(p)) if p > 0 else None


def arrivals(x):
    a = np.abs(x)
    if a.ndim == 2:
        a = a.max(axis=1)
    if a.max() == 0:
        return None
    return dict(first=int(np.argmax(a > 0)), t12=int(np.argmax(a >= 0.12 * a.max())),
                peak=int(np.argmax(a)))


def measure(record):
    k, v, speed = int(record["key"]), int(record["command"]), float(record["speed"])
    t, out = record["trace"], record["out"]
    require(np.isfinite(t).all() and np.isfinite(out).all() and 0 < speed < 20, (k, v, "nonfinite or speed"))
    force = t[:, -1]
    require(force.min() >= 0 and force.max() > 0, (k, v, "contact force"))
    scaled = t[:, :10].reshape(FRAMES, 5, 2) * np.float32(.70)
    require(np.array_equal(scaled[:, 0], out), (k, v, "output stage"))
    full, *parts = scaled.astype(float).transpose(1, 0, 2)
    x = dict(zip(STEMS, parts, strict=True))
    require(bool(np.any(x["near"])) == (k >= 77), "near support")
    require(power(full) > 0 and power(x["wire"]) > 0, (k, v, "silent"))
    residual = power(full - sum(parts)) / power(full)
    require(residual <= 1e-8, (k, v, "decomposition", residual))
    x["mechanism"] = sum(parts[1:])
    x["full"] = full
    for name in STEMS[1:]:
        x["omit_" + name] = sum(x[s] for s in STEMS if s != name)
    ceiling = float(max(np.abs(a).max() for a in x.values()))
    require(ceiling < .68, (k, v, "nonlinear limiter"))
    row = dict(key=k, command=v, speed=speed, relative_rms=residual**.5, ceiling=ceiling,
               samples={s: arrivals(a) for s, a in x.items()}, force=arrivals(force),
               peak_force=float(force.max()), windows={})
    for label, (a, b) in WINDOWS.items():
        y = {s: z[48*a:48*b] for s, z in x.items()}
        p = {s: power(z) for s, z in y.items()}
        require(all(val > 0 or (s == "near" and k < 77) for s, val in p.items()), (k, v, label, "silent"))
        cross = {i + "_" + j: float(2 * np.mean(y[i] * y[j])) for i, j in combinations(STEMS, 2)}
        squares = sum(p[s] for s in STEMS)
        require(abs((squares + sum(cross.values())) / p["full"] - 1) < 2e-4, (k, v, label, "power closure"))
        row["windows"][label] = dict(level={s: db(val) for s, val in p.items()}, pair_cross=cross,
                                     total_interference=db(p["full"] / squares),
                                     wire_interference=db(p["full"] / (p["wire"] + p["mechanism"])))
    return row


def level(row, path, metric):
    if metric == "relative":
        return level(row, path, "attack") - level(row, path, "body")
    return row["windows"][metric]["level"][path]


def decision(values):
    full, wire = values["full"], values["wire"]
    d = np.abs(full - wire)
    n = int(np.sum((d > .1) & (d > np.abs(full) / 2)))
    return dict(n=len(full), above=n, majority=2*n > len(full), median_gap=float(np.median(d)),
                median_change={s: float(np.median(x)) for s, x in values.items()})


def analyze(root):
    data = {name: read(root / name) for name in ("control", "curve")}
    require(data["curve"][:, 1].tobytes() == data["control"][:, 1].tobytes(), "strong command changed")
    require(np.all(data["curve"]["speed"][:, 0] > data["control"]["speed"][:, 0]), "weak speed")
    rows = {(name, k, v): measure(source[k - 21, j])
            for name, source in data.items() for k in KEYS for j, v in enumerate((12, 111))}
    def width(model, k, s, metric):
        return level(rows[model, k, 111], s, metric) - level(rows[model, k, 12], s, metric)
    summary = dict(records=len(rows), max_relative_rms=max(r["relative_rms"] for r in rows.values()),
                   max_pressure=max(r["ceiling"] for r in rows.values()), script=digest(__file__),
                   manifests={m: digest(root / m / "manifest.json") for m in data}, numpy=np.__version__)
    paths = ("full", "wire", "mechanism", "omit_rail", "omit_box", "omit_near")
    for group, keys in GROUPS.items():
        summary[group] = {}
        for metric in (*WINDOWS, "relative"):
            summary[group][metric] = decision({
                s: np.array([width("curve", k, s, metric) - width("control", k, s, metric) for k in keys])
                for s in paths})
    return summary, [dict(model=m, **r) for (m, _, _), r in rows.items()]


if __name__ == "__main__":
    folder = directory(sys.argv[1])
    report, details = analyze(folder)
    for name, payload in (("rows.json", details), ("summary.json", report)):
        path = folder / name
        if path.exists():
            require(json.loads(path.read_bytes()) == payload, f"unexpected change in {name}")
        else:
            write_new(path, payload)
        print(name, digest(path))
