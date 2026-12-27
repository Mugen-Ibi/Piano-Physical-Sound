"""R57j. A different known development grand, no use of fresh recordings."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.beats57 import recovery
from research.experiments.real49 import listen as archive
from research.experiments.wound57 import model

h, p, require = archive.h, archive.p, archive.require
fs = h.m.fs
NAMES = ("control", "full", "openBoth", "wide", "partial", "balance")
FIELD = "out/rd07/b1-freeze/field.json"


def movement(rate, raw, key):
    summary = fs.analyze(rate, raw)
    x, origin, _ = fs.align(rate, raw)
    require(origin == summary["onset"], "Alignment")
    hz = recovery.frequencies(key)
    z = recovery._bins(x, rate, 0, hz, 240, recovery.CENTERS)
    require(z is not None, "Release")
    # No estimated noise floor for edited single-note files.
    y = 10 * np.log10(np.mean(abs(z) ** 2, axis=2) + 1e-24)
    t = recovery.CENTERS - recovery.CENTERS.mean()
    residual = y - y.mean(0) - np.outer(t, t @ y / (t @ t))
    rise = y - np.minimum.accumulate(y, axis=0)
    return summary, {
        "onset": origin,
        "level": float(summary["level_dbfs"]),
        "initial": y[0].tolist(),
        "end": (y[-1] - y[0]).tolist(),
        "ripple": np.sqrt(np.mean(residual**2, 0)).tolist(),
        "recovery": rise.max(0).tolist(),
    }


def baseline():
    manifest = p.ROOT / FIELD
    require(p.digest(manifest) == archive.PINS[FIELD], "Reference list")
    index = h.read(manifest)["rows"]
    group = [r for r in index if 21 <= r["key"] <= 60]
    require(
        [(r["key"], r["velocity"]) for r in group]
        == [(k, v) for k in range(21, 61) for v in range(12, 112, 11)],
        "Subset",
    )
    return group


def one(r, batches):
    k, v = r["key"], r["velocity"]
    path = p.ROOT / "build-rd-ref/bivib/open" / f"{k}-{v}.wav"
    require(p.digest(path) == r["source"], "Recording")
    rate, x = fs.read(path)
    ref, s = movement(rate, x, k)
    require(
        rate == 96000 and ref["onset"] == r["ref_onset"] and float(ref["level_dbfs"]) == r["ref_dbfs"], "B1"
    )
    out = {"key": k, "velocity": v, "source": r["source"], "real": s, "floor": ref["background_dbfs"]}
    for name, b in batches.items():
        digest, y = b.tone(k, v)
        require(np.isfinite(y).all() and abs(y).max() < 1, "Peak")
        test, features = movement(h.pcm.RATE, y, k)
        delta = {field: round(float(value), 6) for field, value in fs.compare(ref, test).items()}
        out[name] = features | {"synth": digest, "delta": delta, "peak": float(abs(y).max())}
        if (not 29 <= k <= 46) or (name == "wide" and k >= 41):
            require(out[name] == out["control"], "Unexpected change")
    return out


def run(root, path):
    study = model.SUITE
    folder = root / "engines"
    bundles = {n: h.provenance(folder, study, n, "B1:21-60") for n in NAMES}
    data = baseline()
    batches = {k: d[0] for k, d in bundles.items()}
    info = {k: d[1] for k, d in bundles.items()}
    files = (
        __file__,
        Path(__file__).with_name("plan.md"),
        archive.__file__,
        recovery.__file__,
        model.__file__,
        fs.__file__,
    )
    scripts = {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in files}
    with ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(lambda r: one(r, batches), data))
    require(
        data == baseline() and all(study.inspect(folder, n)[1] == info[n]["engine"] for n in NAMES), "Inputs"
    )
    result = {
        "study": "R57j",
        "field": archive.PINS[FIELD],
        "inputs": info,
        "scripts": scripts,
        "rows": rows,
        "host": p.environment(),
    }
    if not path.exists():
        p.write_new(path, result)
    require(h.read(path) == result, "Replay mismatch")
    print(len(rows), p.digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.root, args.out)
