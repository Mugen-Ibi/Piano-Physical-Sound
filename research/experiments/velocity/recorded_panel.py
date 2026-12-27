"""Replayable R44b/R45d development panel using identical C ABI inputs and feature code."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.framework import provenance as p
from research.framework.render import Batch
from research.reproduce import canonical

from . import compare, contrasts
from .loss45 import measure as old
from .loss45 import report as metrics

require = compare.require
read = old.historical.read
CLOCKS = ("common", "own")
SOURCES = ("b1", "maps")
IDS = ("id", "set", "key", "v", "t", "dyn", "ped", "sha", "mid")


def setup(suite, root, weak=old.R44, trace=old.R45):
    require(__debug__ and p.digest(trace) == old.PIN, "Earlier cohort required")
    groups, _, ref = old.historical.sources(weak)
    expected = {(r["id"], r["source"]): r for r in read(trace)}
    require(len(expected) == 1146, "Missing earlier record")
    libraries, models = suite.instruments(root / "engines")
    deps = [
        __file__,
        old.__file__,
        old.frame.__file__,
        old.historical.__file__,
        Path(old.frame.__file__).parents[1] / "spectra45/measure.py",
    ]
    stamp = {
        "id": suite.study,
        "scope": "dev",
        "order": list(suite.names),
        "models": models,
        "scripts": old.historical.scripts()
        | {Path(f).relative_to(p.ROOT).as_posix(): p.digest(f) for f in deps},
        "frame": old.PIN,
        "weak": ref,
    }
    return groups, libraries, expected, stamp


def check(items, group, names, invariant):
    require(len(items) == len(group), "Wrong panel size")
    for row, (_, _, previous) in zip(items, group, strict=True):
        require(
            all(row.get(k) == previous.get(k) for k in IDS)
            and row["control"]["pcm"] == previous["control"]["hash"],
            "Changed earlier observation",
        )
        for n in names:
            x = row[n]
            require(len(x["pcm"]) == 64 and np.isfinite(x["peak"]) and x["peak"] > 0, "Invalid peak")
            for clock in CLOCKS:
                require(np.isfinite([x[clock][f] for f in metrics.FIELDS]).all(), "Non-finite measurements")
        invariant(row, previous)


def record(root, suite, invariant, jobs, **inputs):
    start_time = time.monotonic()
    groups, libs, expected, stamp = setup(suite, root, **inputs)
    banks = {k: Batch(v, backend="avx2") for k, v in libs.items()}
    desc = banks["control"].descriptor
    require(desc["rate"] == old.RATE and all(b.descriptor == desc for b in banks.values()), "ABI setup")
    folder = root / "audio"
    folder.mkdir(parents=True)
    p.write_new(
        folder / "start.json",
        {
            "start": p.timestamp(),
            "identity": stamp,
            "jobs": jobs,
            "descriptor": desc,
            "environment": p.environment(),
            "format": "raw float32 stereo",
        },
    )
    count = 0
    with (
        (folder / "rows.jsonl").open("x", encoding="utf8", newline="\n") as stream,
        ThreadPoolExecutor(jobs) as pool,
    ):
        batches = pool.map(lambda g: old.one(g, banks, expected), groups.values())
        for i, (items, group) in enumerate(zip(batches, groups.values(), strict=True), 1):
            check(items, group, suite.names, invariant)
            for row in items:
                print(
                    json.dumps(row, default=compare.plain, allow_nan=False, separators=(",", ":")), file=stream
                )
            count += len(items)
            if i % 10 == 0:
                stream.flush()
                print(i, len(groups), count, flush=True)
    require(count == 970 and setup(suite, root, **inputs)[3] == stamp, "Input drift")
    p.write_new(
        folder / "finish.json",
        {
            "finish": p.timestamp(),
            "count": count,
            "elapsed": time.monotonic() - start_time,
            "rows": p.digest(folder / "rows.jsonl"),
            "start": p.digest(folder / "start.json"),
        },
    )


def replay(root, suite, invariant, **inputs):
    folder = root / "audio"
    initial, end = (read(folder / (key + ".json")) for key in ("start", "finish"))
    require(
        end["start"] == p.digest(folder / "start.json") and end["rows"] == p.digest(folder / "rows.jsonl"),
        "Changed artifact",
    )
    groups, _, _, stamp = setup(suite, root, **inputs)
    require(stamp == initial["identity"], "Changed input")
    rows = [json.loads(b) for b in (folder / "rows.jsonl").read_bytes().splitlines()]
    require(len({r["id"] for r in rows}) == len(rows) == end["count"] == 970, "Incomplete records")
    check(rows, [x for group in groups.values() for x in group], suite.names, invariant)
    return rows, initial, end


def cohort(rows, source, band):
    a, b = compare.BANDS[band]
    return [r for r in rows if r["set"] == source and a <= r["key"] <= b]


def dynamics(rows, names, clock, source, band):
    """Always pair at the same pedal. Preserve the original field order and median-of-errors convention."""
    lo, hi = compare.ENDPOINTS[source][0]
    pairs = contrasts.pairs(cohort(rows, source, band), lo, hi)
    require(pairs and (band != "all" or len(pairs) == (88 if source == "b1" else 20)), "Changed pairs")
    high, low = zip(*pairs, strict=True)
    data = {"keys": [r["key"] for r in high], "n": len(pairs)}
    for name in ("real", *names):
        w, s = (metrics.take(rr, name, clock) for rr in (low, high))
        span = metrics.values(s) - metrics.values(w)
        item = data[name] = {"weak": metrics.endpoints(w), "strong": metrics.endpoints(s)}
        if name == "real":
            actual = span
            continue
        err = span - actual
        if name == "control":
            baseline = abs(err)
        item.update(signed=np.median(err, axis=0).tolist(), error=metrics.change(abs(err), baseline))
    return data


def dynamics_panel(rows, names):
    baseline = read(old.historical.ORIGINAL)["effects"]
    out = {}
    for clock in CLOCKS:
        out[clock] = {}
        for src in SOURCES:
            lo, hi = compare.ENDPOINTS[src][0]
            result = out[clock][src] = {}
            for band in compare.BANDS:
                d = result[band] = dynamics(rows, names, clock, src, band)
                prior = baseline[src]["spans"][f"{lo}-{hi}"][band]["absolute"][0]
                np.testing.assert_allclose(d["control"]["error"]["median"][:3], prior, rtol=0, atol=1e-9)
    return out


def alerts(spans, name):
    out = []
    for clock, group in spans.items():
        for src, series in group.items():
            for band, cell in series.items():
                delta = cell[name]["error"]["delta"]
                for k, value in zip(metrics.FIELDS[:5], delta[:5], strict=True):
                    limit = 0.1 if band == "all" and k in ("body", "bright", "attack") else 0.5
                    if value > limit:
                        out.append([clock, src, band, k, value, limit])
    return out


def checks(rows, name):
    shifts = [1000 * (r[name]["own"]["time"] - r[name]["common"]["time"]) for r in rows]
    return {
        "changed": sum(r[name]["pcm"] != r["control"]["pcm"] for r in rows),
        "max": max(r[name]["peak"] for r in rows),
        "over": sum(r[name]["peak"] > 1 for r in rows),
        "shifts": sum(z != 0 for z in shifts),
        "shift_ms": [min(shifts), max(shifts)],
        "pcm": canonical([r[name]["pcm"] for r in rows]),
    }
