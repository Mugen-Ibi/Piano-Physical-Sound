"""R41d. Validate complete, uninstrumented C ABI traces before considering any timing."""

import argparse
import importlib.util
import json
import os
import sys
from pathlib import Path

import models as experiment

sys.path.insert(0, str(experiment.ledger.ROOT))
from research.benchmarks.host import signals

ledger, require = experiment.ledger, experiment.require
HERE = Path(__file__).resolve().parent
SUITES = (1, 2, 3)
TRIALS = ("base", "repeat", *experiment.CANDIDATES)
GRID = ledger.ROOT / "research/benchmarks/engine_grid.py"


def participants(suite):
    return (*TRIALS, experiment.POSITIVE) if suite == 1 else TRIALS


def identity(engines, root):
    stamp, libraries = experiment.verified(engines)
    host = root / "host"
    compiled = json.loads((host / "compiled.json").read_bytes())
    require(
        compiled["source"] == signals.sources()
        and compiled["program"] == ledger.build_identity(signals.executable(host))
        and compiled["abi"] == ledger.digest(engines / "base/source/engine/include/atelier/atelier.h"),
        "Host changed",
    )
    scripts = {
        "runner": ledger.digest(__file__),
        "grid": ledger.digest(GRID),
        "binding": ledger.digest(ledger.ROOT / "research/framework/native.py"),
    }
    return {"host": compiled, "models": stamp, "scripts": scripts}, libraries


def observe(engines, root):
    root.mkdir(parents=True)
    experiment.verified(engines)
    tool = signals.build(root / "host", engines / "base/source/engine/include")
    stamp, libraries = identity(engines, root)
    grid = importlib.util.find_spec("numpy") is not None
    require(grid or os.name != "nt", "Windows run needs the A05 grid")
    log = {"inputs": stamp, "system": ledger.environment(), "started": ledger.timestamp(), "grid": grid}
    ledger.write_new(root / "start.json", log)
    files = {}
    for suite in SUITES:
        for name in participants(suite):
            library = libraries["base" if name == "repeat" else name]
            path = root / f"{suite}-{name}.bin"
            data = signals.run(tool, library, suite)
            with path.open("xb") as f:
                f.write(data)
            files[path.name] = ledger.digest(path)
            print(suite, name, len(data), files[path.name][:16], flush=True)
    if grid:
        from research.benchmarks import engine_grid

        for k in ("base", *experiment.CANDIDATES):
            path = root / f"grid-{k}.json"
            ledger.write_new(path, engine_grid.run(libraries[k]))
            files[path.name] = ledger.digest(path)
    require(stamp == identity(engines, root)[0], "Build changed during capture")
    ledger.write_new(
        root / "finish.json",
        {"inputs": ledger.digest(root / "start.json"), "files": files, "finished": ledger.timestamp()},
    )


def assess(groups):
    # A failure remains visible as data. Missing measurements are a protocol error.
    holds = {k: [] for k in experiment.CANDIDATES}
    for suite in SUITES:
        rows = groups[signals.NAMES[suite]]
        require(set(rows) == set(participants(suite)), "Missing recording")
        require(not rows["base"]["first_difference"] and rows["base"] == rows["repeat"], "Self control")
        for k, issues in holds.items():
            if rows[k]["first_difference"]:
                issues.append(signals.NAMES[suite])
    positive = groups["transition"][experiment.POSITIVE]["groups"]
    for width in signals.WIDTHS:
        for mode in ("strike", "split"):
            for scope in ("fixed", "round", "flags"):
                cell = positive[f"{width}/{mode}/{scope}"]
                require(
                    cell["calls"] == {"fixed": 128, "flags": 384, "round": 1536}[scope],
                    "Coverage of positive control",
                )
                require(not cell["state"], "Positive control changed host state")
                if scope == "round":
                    require(cell["output"] > 0, "Known public-API difference missed")
                if scope == "fixed":
                    require(cell["output"] == 0, "Known fixed-environment control not reproduced")
    return holds


def grid_check(root, stamp, checked, holds):
    result = {}
    reference = None
    for name in ("base", *experiment.CANDIDATES):
        entry = json.loads(checked(f"grid-{name}.json"))
        data = entry["sweeps"]
        require(
            entry["buffers"] == 4928
            and entry["frames"] == sum(row["frames"] for row in data)
            and entry["fixture"] == stamp["scripts"]["grid"]
            and entry["library"] == stamp["models"]["models"][name]["binary"],
            "A05 identity",
        )
        ids = [(r["backend"], r["hz"], r["velocity"], r["pedal"], r["soft"]) for r in data]
        require(len(set(ids)) == len(ids) == 56, "A05 coverage")
        if reference is None:
            reference = data
        changed = [
            list(case) for case, before, after in zip(ids, reference, data, strict=True) if before != after
        ]
        if changed:
            holds[name].append("grid")
        result[name] = {
            "frames": entry["frames"],
            "buffers": entry["buffers"],
            "changed": changed,
            "file": ledger.digest(root / f"grid-{name}.json"),
        }
    return result


def replay(engines, root):
    stamp, _ = identity(engines, root)
    start = json.loads((root / "start.json").read_bytes())
    end = json.loads((root / "finish.json").read_bytes())
    require(end["inputs"] == ledger.digest(root / "start.json") and start["inputs"] == stamp, "Stale inputs")
    visited = set()

    def checked(name):
        path = root / name
        require(ledger.digest(path) == end["files"][name], "Changed evidence " + name)
        visited.add(name)
        return path.read_bytes()

    groups = {}
    for suite in SUITES:
        label = signals.NAMES[suite]
        a = checked(f"{suite}-base.bin")
        rows = groups[label] = {}
        for name in participants(suite):
            b = a if name == "base" else checked(f"{suite}-{name}.bin")
            rows[name] = signals.compare(suite, a, b)
    holds = assess(groups)
    grid = grid_check(root, stamp, checked, holds) if start["grid"] else None
    require(visited == set(end["files"]), "Unaccounted file")
    return {
        "id": "R41d",
        "source": experiment.BASE,
        "start": start,
        "end": end,
        "comparisons": groups,
        "a05": grid,
        "holds": holds,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("record", "replay", "verify"))
    p.add_argument("engines", type=Path)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    if args.action == "record":
        observe(args.engines, args.root)
    result = replay(args.engines, args.root)
    report = args.root / "summary.json"
    if args.action == "verify":
        require(json.loads(report.read_bytes()) == result, "Saved report differs")
    else:
        ledger.write_new(report, result)
    print(result["holds"], ledger.digest(report))
