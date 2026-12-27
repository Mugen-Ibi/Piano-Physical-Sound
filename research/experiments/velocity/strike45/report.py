"""R45h. Compare the contact duration, modal excitation and real panel on the same keys."""

from __future__ import annotations

import argparse
import gzip
import json
import time
from pathlib import Path

import numpy as np

from ..compliance45 import factors as fx
from ..compliance45 import study as panel_study
from ..wire45 import replay
from . import acquire as a

ORDER, p, require = a.ORDER, a.p, a.require
CLOCKS = a.panel.CLOCKS
START = ("speed", "stiffness_N", "kg", "power", "hysteresis")


def contact(force):
    x = np.asarray(force, float)
    require(
        x.ndim == 1 and x.size and np.isfinite(x).all() and x.min() >= 0 and x.max() > 0,
        "Invalid load time series",
    )
    ms = np.arange(len(x)) / 48
    positive = x > 0
    hits = np.flatnonzero(positive)
    mid = float(x @ ms / x.sum())
    return {
        "impulse_Ns": float(x.sum() / 48000),
        "peak_N": float(x.max()),
        "peak_ms": float(ms[x.argmax()]),
        "centroid_ms": mid,
        "rms_ms": float(np.sqrt(x @ ((ms - mid) ** 2) / x.sum())),
        "duration_ms": float((hits[-1] - hits[0] + 1) / 48),
        "positive_ms": float(len(hits) / 48),
        "pieces": int(1 + np.sum(np.diff(hits) > 1)),
    }


def projected(records):
    result = {}
    for name in ORDER:
        data, launch = zip(*records[name], strict=True)
        observed = replay.compute(data)
        result[name] = {
            x[0]: {"response": z, "mechanics": contact(x[3]) | dict(zip(START, m, strict=True))}
            for x, m, z in zip(data, launch, observed, strict=True)
        }
        print("states", name, len(data), flush=True)
    return result


def matrix(records, group, clock):
    out = {}
    for row in group:
        columns = {}
        for name in ORDER:
            obs = records[name][row["key"], row["v"]]
            panel = row[name][clock]
            series = obs["response"]["windows"]
            fields = obs["mechanics"] | {
                "shape": series["200"]["shape"],
                "loaded": series["200"]["loaded"],
                "held": series["200"]["held"],
                "tint": series["200"]["tint"],
                "R": panel_study.residual_level(panel),
                "attack": panel["attack"],
                **{"coherent_" + ms: x["coherent"] for ms, x in series.items()},
            }
            for k, val in fields.items():
                columns.setdefault(k, []).append(val)
        for k, v in columns.items():
            out.setdefault(k, []).append(v)
    return {k: np.array(v, float) for k, v in out.items()}


def pair(x, y):
    require(x.shape == y.shape and x.ndim == 1 and x.size > 0 and np.isfinite([x, y]).all(), "Pair")
    return {
        "both_up": int(np.sum((x > 0) & (y > 0))),
        "both_down": int(np.sum((x < 0) & (y < 0))),
        "opposite": int(np.sum(x * y < 0)),
        "zero": int(np.sum((x == 0) | (y == 0))),
        "screen": bool(np.median(x) >= 1 and np.median(y) >= 1 and 2 * np.sum((x > 0) & (y > 0)) > len(x)),
    }


def summarize(records, group, clock):
    data = matrix(records, group, clock)
    cols = {k: fx.effects(v) for k, v in data.items()}
    effects = {}
    for name in fx.FACTORS.values():
        values = {k: v[name][0] for k, v in cols.items()}
        effects[name] = {
            "effects": {k: fx.describe(v) for k, v in values.items()},
            "vs_R": {k: pair(values[k], values["R"]) for k in ("shape", "coherent_200")},
        }
    return {"keys": [r["key"] for r in group], "n": len(group), "factors": effects}


def compare(rows, samples):
    tables = {}
    for clock in CLOCKS:
        tests = {}
        for src, vel, n in panel_study.MAIN:
            group = dict(panel_study.groups(rows, src))[vel]
            clean = [r for r in group if panel_study.clearance(r) >= 10]
            require(len(clean) == n, "Wrong exposed endpoints")
            tests[src] = summarize(samples, clean, clock)
        for lo in (21, 45):
            for v in (12, 45, 111):
                group = [r for r in rows if r["set"] == "b1" and lo <= r["key"] < lo + 24 and r["v"] == v]
                require(len(group) == 24, "Velocity or contact group")
                tests[f"{lo}-{lo + 23}-{v}"] = summarize(samples, group, clock)
        tables[clock] = tests
    return {
        "groups": tables,
        "supports": {
            name: all(
                tables[clock][src]["factors"][name]["vs_R"]["shape"]["screen"]
                for clock in CLOCKS
                for src, _, _ in panel_study.MAIN
            )
            for name in fx.FACTORS.values()
        },
    }


def run(root, out, old, verify):
    start = time.monotonic()
    sources = [
        Path(v)
        for v in (
            __file__,
            a.__file__,
            replay.__file__,
            fx.__file__,
            fx.factorial.__file__,
            panel_study.__file__,
            a.HERE / "test_contact.py",
        )
    ]
    histories = a.verified(root, out, old)
    rows, _, _ = a.panel_inputs(root)
    design = {
        "sources": {s.relative_to(p.ROOT).as_posix(): p.digest(s) for s in sources},
        "capture": p.digest(out / "proof.json"),
        "order": list(ORDER),
        "id": "R45h",
        "earlier": p.digest(old / "proof.json"),
    }
    samples = projected(histories)
    result = compare(rows, samples)
    sequence = [
        {"name": name, "k": k, "v": v, **data}
        for name, notes in samples.items()
        for (k, v), data in notes.items()
    ]
    serial = (json.dumps(sequence, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
    file = out / "observations.json.gz"
    if not verify:
        with file.open("xb") as stream:
            stream.write(gzip.compress(serial, compresslevel=9, mtime=0))
    require(gzip.decompress(file.read_bytes()) == serial, "Reconstructed measurements differ")
    peak = max(max(r["response"]["errors"].values()) for r in sequence)
    descriptor = design | result | {"details": p.digest(file), "notes": len(sequence), "worst_relative": peak}
    summary = out / "summary.json"
    if not verify:
        p.write_new(summary, descriptor | {"seconds": time.monotonic() - start, "ended": p.timestamp()})
    require(
        {k: v for k, v in a.panel.read(summary).items() if k not in ("seconds", "ended")} == descriptor,
        "Report",
    )
    print(len(sequence), peak, result["supports"], p.digest(summary))


if __name__ == "__main__":
    a0 = argparse.ArgumentParser(description=__doc__)
    a0.add_argument("panel", type=Path)
    a0.add_argument("out", type=Path)
    a0.add_argument("--earlier", type=Path, default=a.DEFAULT)
    a0.add_argument("--verify", action="store_true")
    args = a0.parse_args()
    run(args.panel, args.out, args.earlier, args.verify)
