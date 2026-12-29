"""R41e. Validate R41d sources and the R31 instrumented and full paths before timing."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "contract"))
import models

prior = models.r41
original, fb, ledger, variant = prior.r31, prior.fb, models.ledger, models.variant
require = models.require
PLAN = ledger.ROOT / "docs/rd07/first-step-cost-plan.md"
SOURCE = models.BASE
ROOT = ledger.ROOT / "artifacts/rd07/contract41"
ABI = ROOT / "win1"
MODELS = ("base", *models.CANDIDATES)
WIN = "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c"
UBUNTU = "7467b2636609b0c655da97ee6bc070ef3ec62d3be6e301e5b8c2552320a1c135"


def read(path):
    return json.loads(path.read_bytes())


def scripts():
    return {
        "experiment": ledger.digest(__file__),
        "protocol": ledger.digest(PLAN),
        "archive": models.scripts(),
        "driver": original.driver(),
    }


def proof_of_abi():
    for directory, expect in (("win1", WIN), ("linux1", UBUNTU)):
        path = ROOT / directory / "run/summary.json"
        require(ledger.digest(path) == expect, "ABI result changed")
        data = read(path)
        require(
            data["source"] == SOURCE and data["holds"] == {k: [] for k in MODELS[1:]}, "ABI evidence incomplete"
        )
    base = models.verified(ABI / "engines")[0]
    require(
        base == read(ABI / "run/summary.json")["start"]["inputs"]["models"], "Different R41d Windows builds"
    )
    return {"win": WIN, "linux": UBUNTU, "trees": {k: base["models"][k] for k in MODELS}}


def wire(name):
    return ABI / "engines" / name / "source/engine"


def setup(root, name, workers):
    path = (root / name).resolve()
    path.mkdir()
    model = wire(name)
    cmd = [
        [
            "cmake",
            "-S",
            str(original.HERE),
            "-B",
            "obj",
            "-A",
            "x64",
            "-DATELIER_MODEL_DIR=" + str(model.resolve()),
        ],
        ["cmake", "--build", "obj", "--config", "Release", "--parallel", str(workers)],
    ]
    start = time.monotonic()
    (path / "first_strings.cpp").write_text(
        original.record_model((model / models.WIRE).read_text(encoding="utf8")), encoding="utf8", newline="\n"
    )
    with (path / "build.log").open("xb") as f:
        for action in cmd:
            subprocess.run(action, cwd=path, check=True, stdout=f, stderr=subprocess.STDOUT)
    binaries = {k: ledger.build_identity(fb.exe(path, k)) for k in original.KINDS}
    ledger.write_new(
        path / "build.json",
        {
            "time": ledger.timestamp(),
            "seconds": time.monotonic() - start,
            "commands": cmd,
            "binaries": binaries,
            "model": name,
            "source": variant.files(model),
            "record": ledger.digest(path / "first_strings.cpp"),
        },
    )
    return name


def verify_binaries(root, name):
    path = root / name
    record = read(path / "build.json")
    model = wire(name)
    instrument = path / "first_strings.cpp"
    require(
        record["model"] == name
        and record["source"] == variant.files(model)
        and record["record"] == ledger.digest(instrument)
        and instrument.read_text(encoding="utf8")
        == original.record_model((model / models.WIRE).read_text(encoding="utf8")),
        "Different observation model: " + name,
    )
    require(set(record["binaries"]) == set(original.KINDS), "Missing executable")
    for k, b in record["binaries"].items():
        require(ledger.build_identity(fb.exe(path, k)) == b, "Changed R31 instrument: " + k)
    return record


def manifest(root):
    start = read(root / "begin.json")
    require(start["scripts"] == scripts() and start["source"] == proof_of_abi(), "Wrong builds")
    entries = {}
    options = None
    for name in MODELS:
        info = verify_binaries(root, name)
        flags = info["binaries"]["full"]["observed_cmake"]
        if options is None:
            options = flags
        require(flags and flags == options, "Different compilation settings")
        entries[name] = {
            "start": ledger.digest(root / name / "build.json"),
            "programs": {k: r["sha256"] for k, r in info["binaries"].items()},
        }
    return {"start": ledger.digest(root / "begin.json"), "binaries": entries, "options": options}


def build(root, workers, parallel):
    root.mkdir(parents=True)
    start = {
        "time": ledger.timestamp(),
        "source": proof_of_abi(),
        "scripts": scripts(),
        "host": ledger.environment(),
        "workers": workers,
        "parallel": parallel,
    }
    ledger.write_new(root / "begin.json", start)
    with ThreadPoolExecutor(parallel) as pool:
        for name in pool.map(lambda n: setup(root, n, workers), MODELS):
            print(name, flush=True)
    ledger.write_new(root / "builds.json", manifest(root))


def locked(root):
    data = manifest(root)
    require(data == read(root / "builds.json"), "Build inventory changed")
    return data


def compare(root):
    earlier = locked(root)
    start = ledger.timestamp()
    rows = {}
    for name in MODELS[1:]:
        trees = {"base": root / "base", "candidate": root / name}
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            standard = fb.proof(trees, Path(tmp))
            edges = fb.edges(trees, Path(tmp), False)
        rows[name] = {"standard": standard, "edges": edges}
    require(earlier == locked(root), "Updated during checks")
    ledger.write_new(
        root / "proof.json",
        {
            "id": "R41e",
            "started": start,
            "ended": ledger.timestamp(),
            "build": ledger.digest(root / "builds.json"),
            "records": rows,
        },
    )


def proof(root):
    data = read(root / "proof.json")
    build = locked(root)
    require(
        data["id"] == "R41e"
        and data["build"] == ledger.digest(root / "builds.json")
        and set(data["records"]) == set(MODELS[1:]),
        "Incomplete proof",
    )
    cases = {(c, k) for c in fb.cases() for k in original.KINDS[:3]}
    grid = {(f, k, p) for f in (44100, 48000, 96000) for k in ("edges", "sse_edges") for p in range(6)}
    result = {}
    for rows in data["records"].values():
        require(
            len(rows["standard"]) == 54
            and {(tuple(t["case"]), t["kind"]) for t in rows["standard"]} == cases
            and len(rows["edges"]) == 36
            and {(t["rate"], t["kind"], t["partition"]) for t in rows["edges"]} == grid,
            "Wrong coverage",
        )
        require(rows == data["records"]["first"], "Base traces differ")
        for t in rows["standard"]:
            if t["kind"] == "full":
                result[tuple(t["case"])] = t["sha256"]
    require(set(result) == set(fb.cases()), "Missing full waveforms")
    return result, build


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "proof", "check"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=2, choices=(1, 2, 3, 4))
    parser.add_argument("--parallel", type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    if args.command == "build":
        build(args.root, args.workers, args.parallel)
        locked(args.root)
    else:
        if args.command == "proof":
            compare(args.root)
        print(len(proof(args.root)[0]), ledger.digest(args.root / "proof.json"))
