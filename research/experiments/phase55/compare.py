"""R55g development NO only. Save each new 24-bit render and repeat its measurement."""

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.sources54 import paired as z

from . import check
from .model import SUITE, base

h, p, require = z.h, z.p, z.require
OLD = ("control", "noiseOnly")
NEW = "sameHiss"


def summary(rows):
    for vel in "PMF":
        group = [r for r in rows if r["id"].startswith(vel)]
        require(len(group) == 30, "Dynamic count")
        for clock in ("fixed", "detected"):
            for key in ("T", "bands"):
                errors = np.array([z.diffs(group, n, key, clock, True) for n in (*OLD, NEW)])
                if key == "bands":
                    errors = errors[:, :, 1]
                a, b = errors[1:] - errors[0]
                print(
                    vel,
                    clock,
                    key,
                    "median errors",
                    np.median(errors, axis=1).round(3),
                    "both better",
                    sum((a < 0) & (b < 0)),
                    "opposite",
                    sum(a * b < 0),
                    "median absolute error gap",
                    round(float(np.median(abs(a - b))), 3),
                )
                for r, x, y in zip(group, a, b, strict=True):
                    r.setdefault("deltaAbsError", {})[clock + "-" + key] = [float(x), float(y)]


def run(root, verify=False):
    engines, tracks = root / "engines", root / "tracks"
    if not verify:
        root.mkdir(parents=True)
        check.run(root / "checks")
        SUITE.build(engines, NEW, 3)
        tracks.mkdir()
    trials = {n: z.matches.selected(check.A1, base.SUITE, n) for n in OLD}
    source = h.panels()["r32"]["rows"]
    require(list(trials["control"][0].values()) == source, "Reference")
    rows = [r for r in source if r["style"] == "NO"]
    require(len(rows) == 90 and all(len(r["keys"]) == 1 for r in rows), "Single notes")
    panel = {r["id"] for r in z.v.g.selected()}
    batch, meta = h.provenance(engines, SUITE, NEW, "NO")
    files = (
        __file__,
        check.__file__,
        z.__file__,
        z.matches.__file__,
        z.v.__file__,
        z.v.g.__file__,
        z.c.__file__,
        z.f.__file__,
    )
    info = {
        "study": "R55g",
        "host": p.environment(),
        "new": meta,
        "baseline": {n: trials[n][2] for n in OLD},
        "code": {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in files},
        "checks": [p.digest(root / "checks" / f) for f in ("blocks.json", "probe/finish.json")],
    }
    if not verify:
        p.write_new(root / "start.json", info)
    require(h.read(root / "start.json") == info, "Changed inputs")

    def one(row):
        measured = h.evaluate(row, batch, None, False)
        name = row["id"]
        data = z.one(row, trials | {NEW: ({name: measured}, batch, None)}, panel)
        _, _, events = h.performance(row)
        digest, signal = batch.performance(*events)
        require(digest == measured["synth"], "Synthesis changed")
        path = tracks / (name + ".npy")
        if not verify:
            with path.open("xb") as stream:
                np.save(stream, signal.astype("<f4"), allow_pickle=False)
        require(np.array_equal(signal, np.load(path, allow_pickle=False)), "Changed samples")
        return data | {"track": p.digest(path), "row": measured}

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(one, rows))
    require(SUITE.inspect(engines, NEW)[1] == meta["engine"], "Changed engine")
    require(all(z.matches.selected(check.A1, base.SUITE, n)[2] == trials[n][2] for n in OLD), "Baseline")
    summary(results)
    path = root / "timing.json"
    result = {"start": p.digest(root / "start.json"), "results": results}
    if not verify:
        p.write_new(path, result)
    require(h.read(path) == result, "Changed measurements")
    print(p.digest(path))


if __name__ == "__main__":
    target = Path(sys.argv[1])
    if len(sys.argv) == 2:
        run(target)
    elif sys.argv[2:] != ["--verify"]:
        raise SystemExit("Expected <new-directory> or <existing-directory> --verify")
    run(target, verify=True)
