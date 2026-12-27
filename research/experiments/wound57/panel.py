"""Source-locked winding sensitivity at fixed H1..H12 and M1. Strict unaffected-note controls."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.beats57 import panel as a
from research.experiments.mobility53 import partials as pitch

from . import model

h, p, require = a.h, a.p, a.require


def features(x, fs, t, key, off):
    y = h.c.highpass(fs, x)[: round(off * fs)]
    windows = a.recovery.measure(y, fs, t, key)
    require(windows["240"] is not None, "Insufficient duration")
    spec = pitch.spectrum(y, fs, t + 0.060)
    center = 440.0 * 2 ** ((key - 69) / 12)
    peaks = [list(pitch.peak(spec, center * i)) for i in range(1, 13)]
    return windows | {"peaks": peaks}


def measure(row, batch, nochange):
    perf, _, events = h.performance(row)
    on, off, k, _ = perf.notes[0]
    measured = h.evaluate(row, batch, None, False)
    digest, y = batch.performance(*events)
    require(measured["synth"] == digest, "Render changed")
    if nochange:
        require(row == measured, "Unintended change " + row["id"])
    require(np.isfinite(y).all(), "Nonfinite")
    t = on + measured["offsets_ms"][1] * 0.001
    return {"row": measured, "features": features(y, h.pcm.RATE, t, k, off)}


def reference(source, original):
    result = {}
    for row, m in zip(source, original, strict=True):
        perf, file, _ = h.performance(row)
        on, off, key, _ = perf.notes[0]
        fs, x = h.m.fs.read(file, seconds=6)
        t = on + row["offsets_ms"][0] * 0.001
        ref = features(x, fs, t, key, off)
        require(
            row["id"] == m["id"] and all(ref[k] == m["real_metrics"][k] for k in ("160", "240", "320")),
            "Baseline measurement",
        )
        result[row["id"]] = ref
    return result


def save(out, data):
    if not out.exists():
        p.write_new(out, data)
    require(h.read(out) == data, "Different data " + out.name)
    print(out.name, p.digest(out), flush=True)


def run(root, base, subset, study=model.SUITE):
    lib = root / "engines"
    engines = study.names if not subset else subset
    require(set(engines) <= set(study.names) and len(set(engines)) == len(engines), "Invalid subset")
    out = root / "tones"
    out.mkdir(exist_ok=True)
    records = h.read(base)
    require(records["id"] == "R57a" and records["control"] == a.PIN, "Different panel")
    require(all(p.digest(p.ROOT / path) == tag for path, tag in records["scripts"].items()), "Changed R57a")
    source = [r for r in h.panels()["r32"]["rows"] if r["style"] == "NO" and r["keys"][0] <= 60]
    require(len(source) == len(records["rows"]) == 42, "Count")
    scripts = [__file__, a.__file__, a.recovery.__file__, pitch.__file__]
    inputs = {
        "baseline": p.digest(base),
        "environment": p.environment(),
        "scripts": {Path(k).resolve().relative_to(p.ROOT).as_posix(): p.digest(k) for k in scripts},
    }
    save(out / "reference.json", {"inputs": inputs, "notes": reference(source, records["rows"])})
    for n in engines:
        batch, identity = h.provenance(lib, study, n, "NO")

        def one(row, batch=batch, n=n):
            key = row["keys"][0]
            unchanged = (
                n in ("control", "null") or key < 29 or key >= 47 or (n in ("fixed", "wide") and key >= 41)
            )
            return measure(row, batch, unchanged)

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(one, source))
        require(study.inspect(lib, n)[1] == identity["engine"], "Build changed")
        if n in ("control", "null"):
            for r, m in zip(results, records["rows"], strict=True):
                require(
                    all(r["features"][k] == m["control_metrics"][k] for k in ("160", "240", "320")), "Control"
                )
        save(out / (n + ".json"), {"inputs": inputs, "engine": identity, "notes": results})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("base", type=Path)
    parser.add_argument("selection", nargs="*")
    args = parser.parse_args()
    run(args.root, args.base, args.selection)
