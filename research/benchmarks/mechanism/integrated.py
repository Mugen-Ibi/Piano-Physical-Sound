"""Replay A12 against both its exact parent and the last accepted sound change (R32)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import equivalence as eq

sys.path.insert(0, str(HERE.parents[2]))
from research.framework.provenance import write_new

read, require, digest = eq.read, eq.require, eq.digest
ROOT = eq.ROOT
REF = ROOT / "research/measurements/rd07"
REVISIONS = {
    "before": "9bba692529d84fd36135f8cb374e3213f2c48745",
    "tree": "a2ad0fc201d5a350e2859ffbf726f01eb9c33a9d",
}
TEMPLATES = [
    "benchmarks/engine_grid.py",
    "benchmarks/snapshot.py",
    "benchmarks/equivalence.py",
    "tools/contactsolver.py",
    "tools/string_probe.py",
]


def git(*args, cwd=ROOT):
    return subprocess.check_output(["git", *args], cwd=cwd)


def commit(ref):
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def engine_tree(path, revision):
    require(git("rev-parse", "HEAD", cwd=path).decode().strip() == revision, "different worktree")
    require(
        not git(
            "status",
            "--porcelain",
            "--",
            "engine",
            "applications",
            "examples",
            "tests",
            "research",
            "benchmarks",
            "tools",
            cwd=path,
        ),
        "changed worktree",
    )
    return git("rev-parse", revision + ":engine").decode().strip()


def releases(root):
    records = {}
    signal = read(REF / "r32-signal.json")
    grid = read(REF / "r32-grid.json")
    traces = read(eq.REF / "traces-a06.json")
    for n, (tag, rev) in enumerate(REVISIONS.items()):
        source = root / tag
        run = root / ("trial" + str(n))
        release = run / "win/Release"
        tree = engine_tree(source, rev)
        require(all(digest(ROOT / "research" / p) == digest(source / p) for p in TEMPLATES), "test fixture changed")
        buffers = eq.snapshot(run / "signals", signal)
        groups = eq.grid(run / "grid.json", grid)
        for field, name in [
            (buffers["cli"], "atelier.exe"),
            (buffers["probe"], "perf.exe"),
            (groups["library"], "atelier_engine.dll"),
        ]:
            require(digest(release / name) == field, "changed release file " + name)
        for row in signal["examples"]:
            require(digest(source / "examples" / row["score"]) == row["input"], "changed example")
        forces = eq.traces(run / "trace/sse", run / "paired/avx")
        require(forces == traces, "force files, retirement, or reference changed")
        records[tag] = {
            "commit": rev,
            "tree": tree,
            "snapshot": buffers,
            "grid": groups,
            "force_files": forces,
            "pairs": digest(run / "paired/avx/paired.json"),
            "build": digest(run / "win.log"),
        }
    return records


def continuity(root):
    # Recreate the historical comparator *before* trim and isolate that intervention.
    old = read(eq.REF / "contact-a06.json")
    previous = read(root / "anchor-87ddf3e/paired/avx/paired.json")
    adjusted = read(root / "anchor-28792b5/paired/avx/paired.json")
    require(old == previous and len(old) == 12, "old A06 reproduction failed")
    require(
        git("diff", "--name-only", "87ddf3e", "28792b5", "--", "engine").splitlines()
        == [b"engine/parameters/regulation.h"],
        "unexpected source delta",
    )
    origins = {}
    for ref in ("87ddf3e", "28792b5"):
        directory = root / ("anchor-" + ref)
        record = read(directory / "origin.json")
        require(record["commit"] == commit(ref), "source commit")
        files = git("ls-tree", "-r", "--name-only", ref, "--", "engine").decode().splitlines()
        for path in files:
            require((directory / path).read_bytes() == git("show", ref + ":" + path), "historical file " + path)
        origins[ref] = record
    for a, b in zip(old, adjusted, strict=True):
        require(
            set(a) == set(b) and {key for key in a if a[key] != b[key]} <= {"bankDifference_dB"},
            "unexpected pre-trim change",
        )
    for n in (0, 1):
        require(read(root / f"trial{n}/paired/avx/paired.json") == adjusted, "R32 contact mismatch")
    require(
        all(x["unequal"] == x["retirementDiffFrames"] == x["maxForceGap_N"] == 0 for x in adjusted),
        "lane mismatch",
    )
    return {
        "origins": origins,
        "r32": adjusted,
        "baseline": eq.stable(old),
        "events": sum(x["events"] for x in adjusted),
        "frames": sum(x["frames"] for x in adjusted),
        "loaded": sum(x["forceFrames"] for x in adjusted),
        "pre_trim_change_db": [
            y["bankDifference_dB"] - x["bankDifference_dB"] for x, y in zip(old, adjusted, strict=True)
        ],
    }


def catalog(root):
    folder = root / "trial1/catalog"
    current = read(folder / "catalog.json")
    expected = read(REF / "r32-integration.json")["coefficients"]
    for name, value in current["grids"].items():
        require(digest(folder / (name + ".csv")) == value["sha256_lf"], "sample grid changed")
        if name in expected:
            require(expected[name]["integrated"] == value["sha256_lf"], "regressed grid " + name)
    require(
        set(current["grids"]) == set(expected) | {"drive", "frame"}
        and current["grids"]["drive"]["rows"] == 88
        and current["grids"]["frame"]["rows"] == 32,
        "coefficient coverage",
    )
    require(current["literals"] == digest(folder / "literals.tsv"), "literal census")
    require(
        current["executable"] == digest(root / "trial1/research/Release/coefficients.exe"), "coefficient probe"
    )
    for name, value in current["catalog"].items():
        require(digest(root / "tree/research/parameters" / name) == value, "catalog source")
    return {
        "hash": digest(folder / "catalog.json"),
        "families": current["families"],
        "files": len(current["source"]["files"]),
        "quantities": len(set().union(*(set(f["ranges"]) for f in current["grids"].values()))),
        "grids": {k: [d["rows"], d["sha256_lf"]] for k, d in current["grids"].items()},
    }


def verify(root):
    source = TEMPLATES + [
        "benchmarks/mechanism/integrated.py",
        "measurements/rd07/r32-grid.json",
        "measurements/rd07/r32-signal.json",
        "measurements/rd07/r32-integration.json",
        "measurements/architecture/traces-a06.json",
        "measurements/architecture/contact-a06.json",
    ]
    return {
        "study": "A12",
        "version": 1,
        "fixtures": {f: digest(ROOT / "research" / f) for f in source},
        "releases": releases(root),
        "contact": continuity(root),
        "catalog": catalog(root),
    }


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("root", type=Path)
    arg.add_argument("--verify", action="store_true")
    args = arg.parse_args()
    result = verify(args.root)
    path = args.root / "integrated.json"
    if not args.verify:
        write_new(path, result)
    require(read(path) == result, "changed A12 regression proof")
    print("A12 exact", digest(path))
