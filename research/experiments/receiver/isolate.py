"""A10f receiver-only state transitions, compared before output processing."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from research.framework import observation
from research.framework import provenance as ledger

from . import models

HERE = Path(__file__).resolve().parent
VALUES = ("0", "5e-19", "5e-13", "2e-12")
GRID = tuple(product((44100, 96000), (1, 2), (21, 60, 88, 89), (0, 13, 63), (1, 7, 8, 31, 51, 63), VALUES))
OUTPUT = "states.f32"


def config(root, name):
    folder = root / "engines" / name
    models.verify(folder.parent, name)
    return {
        "folder": folder,
        "target": root / "capture" / ("probe_" + name),
        "scripts": [__file__, models.__file__],
        "sources": {s: (HERE / s).read_bytes() for s in ("isolate.cpp", "CMakeLists.txt")},
        "stimulus": "".join(" ".join(map(str, row)) + "\n" for row in GRID).encode(),
        "label": "A10f-" + name,
        "outputs": {"isolate": [OUTPUT]},
    }


def differences(left, right):
    if not (left.shape == right.shape and left.dtype == right.dtype == np.dtype("<f4")):
        raise ValueError("Mismatched observation layout")
    if not np.isfinite(left).all() or not np.isfinite(right).all():
        raise ValueError("Nonfinite response")
    changed = left.view("<u4") != right.view("<u4")
    peak = float(abs(left.astype(np.float64) - right).max())
    return int(np.count_nonzero(changed)), peak


def compare(row, cut):
    # Last two words are the final modal coordinates, not pressure.
    if row.shape != (3, 130) or not 0 < cut < 64:
        raise ValueError("Expected three 64-frame observations")
    closed, full, split = row
    t = 2 * cut
    return {
        "future": differences(closed[:t], full[:t]),
        "prefix": differences(split[:t], full[:t]),
        "suffix": differences(split[t:128], full[t:128]),
        "final": differences(split[128:], full[128:]),
    }


def summary(rows):
    def category(key):
        changed = [i for i, r in enumerate(rows) if r[key][0]]
        outcome = {
            "different": len(changed),
            "numeric": sum(r[key][1] != 0 for r in rows),
            "floats": sum(r[key][0] for r in rows),
            "peak": max(r[key][1] for r in rows),
            "by_x": [sum(GRID[i][-1] == x for i in changed) for x in VALUES],
            "by_width": [sum(GRID[i][1] == w for i in changed) for w in (1, 2)],
            "by_key": [sum(GRID[i][2] == k for i in changed) for k in (21, 60, 88, 89)],
            "by_phase": [sum(GRID[i][3] == p for i in changed) for p in (0, 13, 63)],
            "negative": [i for i in changed if GRID[i][-1] in ("0", "2e-12") or GRID[i][2] == 89],
        }
        if changed:
            outcome["first"] = GRID[changed[0]]
        return outcome

    return {k: category(k) for k in rows[0]}


def study(root):
    signals, versions = {}, {}
    for name in models.PRIMARY:
        info = config(root, name)
        proof = observation.verify(**info)
        record = info["target"] / OUTPUT
        raw = np.fromfile(record, dtype="<f4").reshape(len(GRID), 3, 130)
        rows = [compare(row, g[-2]) for g, row in zip(GRID, raw, strict=True)]
        one, two = [raw[[g[1] == j for g in GRID]] for j in (1, 2)]
        versions[name] = {
            "comparisons": summary(rows),
            "widths": differences(one, two),
            "engine": proof["start"]["design"]["engine"],
            "raw": ledger.digest(record),
            "executable": proof["result"]["outputs"]["isolate"]["binary"]["sha256"],
            "proof": ledger.digest(info["target"] / "finish.json"),
            "seconds": proof["result"]["elapsed"],
        }
        signals[name] = raw
    first = signals["off"]
    for name, raw in signals.items():
        for index, trial in enumerate(("closed", "full", "split")):
            delta = raw[:, index, :128].astype(np.float64) - first[:, index, :128]
            changed = np.any(raw[:, index, :128].view("<u4") != first[:, index, :128].view("<u4"), axis=1)
            versions[name].setdefault("against_off", {})[trial] = {
                "different": int(changed.sum()),
                "peak": float(abs(delta).max()),
            }
    return {
        "experiment": "A10f",
        "schema": 1,
        "grid": len(GRID),
        "x": VALUES,
        "keys": [21, 60, 88, 89],
        "phases": [0, 13, 63],
        "versions": versions,
        "source": ledger.digest(__file__),
        "numeric": ledger.digest(HERE / "isolate.cpp"),
        "models": ledger.digest(models.__file__),
        "design": ledger.digest(info["target"] / "grid.txt"),
        "host": proof["start"]["host"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--parallel", type=int, default=2)
    p.add_argument("--out", type=Path, help="Reanalyze and verify the raw observations only")
    a = p.parse_args()
    if a.out is None:
        # Resolve the common parent before independent MSBuild processes start.
        (a.root / "capture").mkdir(parents=True)

        def sample(name):
            observation.run(**config(a.root, name), jobs=a.parallel)
            return name

        with ThreadPoolExecutor(max_workers=a.jobs) as pool:
            for name in pool.map(sample, models.PRIMARY):
                print(name, flush=True)
    out = study(a.root)
    ledger.write_new(a.out or (a.root / "receiver.json"), out)
    for name, data in out["versions"].items():
        print(name, data["widths"], {k: v["different"] for k, v in data["comparisons"].items()})


if __name__ == "__main__":
    main()
