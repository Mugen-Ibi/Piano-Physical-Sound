"""Fixed build identities and schedules for R38l. No recording or timing here."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CAPACITY = HERE.parent / "capacity"
# Both free/ and capacity/ provide report.py. Keep the local one first
# even when unittest starts at the repository root.
sys.path[:0] = [str(HERE), str(CAPACITY), str(ROOT)]
import cases
import run as capacity
import stats

from research.experiments.coupled.free import variants
from research.framework import provenance as ledger

RD = ROOT / "artifacts/rd07"
WORK = RD / "free-cost38"
PLAN = ROOT / "docs/rd07/precision-cost-plan.md"
MODELS = ("control", "D1", "L1", "V1", "D3", "V3")
PAIRS = (("D1", "L1"), ("D1", "V1"), ("D3", "V3"), ("L1", "V1"))
WIDTHS = ("sse2", "avx2")
KEYS = (21, 40, 64, 96)
MOMENTS = ("strike", "contact", "transition", "next", "ring", "retrigger")
TARGETS = ("capacity", "key_sse2", "key_avx2")
SEED = 3812
WORKLOADS = tuple(
    (width, rate, keys)
    for width in WIDTHS
    for rate, keys in ((0, 0), (48000, 1), (48000, 8), (48000, 88), (96000, 1), (96000, 8), (96000, 88))
)


def require(value, reason):
    if not value:
        raise ValueError(reason)


def read(file):
    return json.loads(file.read_bytes())


def case(rate, keys):
    require(rate in (48000, 96000) and keys in (1, 8, 88), "Unplanned case")
    period = 128 * rate // 1000
    return cases.Case("free38", rate, 64, keys, 4 * period // 64)


def events(c):
    period = c.frames // 4
    notes = [21 + (39 + i * 35) % 88 for i in range(c.keys)]
    stream = [(0, 2, 64, 127)]
    for j, (velocity, shift) in enumerate(zip((112, 75, 127, 37), (0, 127, 0, 64), strict=True)):
        start = j * period
        stream.append((start, 2, 67, shift))
        stream.extend((start, 1, key, velocity) for key in notes)
        stream.extend((start + 3 * period // 4, 0, key, 0) for key in notes)
    stream.append((stream[-1][0], 2, 64, 0))
    require(len(set(notes)) == c.keys and all(t % c.block == 0 for t, *_ in stream), "Event split")
    return stream


def window(c, i):
    cycle, offset = divmod(i, c.blocks // 4)
    if not offset:
        return "retrigger" if cycle else "initial"
    if offset < c.blocks // 8:
        return "early"
    if offset < 3 * c.blocks // 16:
        return "free"
    return "release"


def schedule():
    rng = random.Random(SEED)
    tours = []
    for _ in range(4):
        row = [
            [*setting, model]
            for setting in rng.sample(WORKLOADS, len(WORKLOADS))
            for model in rng.sample(MODELS, len(MODELS))
        ]
        tours.extend([row, list(reversed(row))])
    plan = [[i, *job] for i, tour in enumerate(tours) for job in tour]
    require(len(plan) == 672 and len(set(map(tuple, plan))) == 672, "Tour coverage")
    return plan


def engine(name):
    prior = name not in variants.PARENTS
    folder = RD / ("r38e/full1" if prior else "free38/full2") / "engines" / name
    api = variants.old.old if name == "control" else variants
    lib = api.verify(folder.parent, name)
    require(variants.SOURCE == "343395634626770e59993156249754617a36f763", "Wrong base")
    return folder / "source/engine", {
        "source": variants.SOURCE,
        "library": ledger.digest(lib),
        "build": ledger.digest(folder / "finish.json"),
        "patch": ledger.digest(folder / "model.patch"),
    }


def sources():
    files = [HERE / n for n in ("CMakeLists.txt", "key.cpp", "plan.py")]
    files.extend([CAPACITY / "CMakeLists.txt", CAPACITY / "capacity.cpp", PLAN])
    files.extend(Path(m.__file__) for m in (capacity, cases, stats, variants, ledger))
    return {p.relative_to(ROOT).as_posix(): ledger.digest(p) for p in files}


def earlier():
    earlier = ROOT / "research/measurements/rd07"
    state = earlier / "precision-tail-observations.json"
    abi = earlier / "precision-tail-public.json"
    result = read(state)
    public = read(abi)["results"]
    require(not result["changes"], "Earlier force discrepancy")
    for name in variants.PARENTS:
        for stage, count in (("probes", 3432), ("repeat", 1188)):
            r = result["engines"][name][stage]
            require(not r["changed"] and r["new"] == r["old"] and r["n"] == count, "Earlier probe discrepancy")
        require(public[name]["checks"] == 216 and not public[name]["different"], "Prior ABI not verified")
    return {p.name: ledger.digest(p) for p in (state, abi, earlier / "precision-tail-state.zip")}


def exe(root, name, target):
    return root / "builds" / name / "obj/Release" / (target + ".exe")


def make(root, name, jobs):
    path = root / "builds" / name
    path.mkdir(parents=True)
    directory, fingerprint = engine(name)
    commands = [
        [
            "cmake",
            "-S",
            str(HERE),
            "-B",
            "obj",
            "-A",
            "x64",
            "-DATELIER_MODEL_DIR=" + str(directory),
            "-DPACKED=" + ("ON" if name.startswith("V") else "OFF"),
        ],
        ["cmake", "--build", "obj", "--config", "Release", "--parallel", str(jobs), "--target", *TARGETS],
    ]
    with (path / "build.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, cwd=path, check=True, stdout=log, stderr=subprocess.STDOUT)
    require(engine(name)[1] == fingerprint, "Changed engine")
    binaries = {target: ledger.build_identity(exe(root, name, target)) for target in TARGETS}
    ledger.write_new(path / "build.json", {"input": fingerprint, "commands": commands, "binaries": binaries})
    return name


def build(root, jobs, parallel):
    root.mkdir(parents=True)
    stamp = {
        "source": sources(),
        "previous": earlier(),
        "system": ledger.environment(),
        "started": ledger.timestamp(),
        "jobs": jobs,
        "parallel": parallel,
    }
    ledger.write_new(root / "start.json", stamp)
    with ThreadPoolExecutor(parallel) as pool:
        for model in pool.map(lambda label: make(root, label, jobs), MODELS):
            print(model, flush=True)
    ledger.write_new(root / "builds.json", inspect(root))


def inspect(root):
    start = read(root / "start.json")
    require(start["source"] == sources() and start["previous"] == earlier(), "Changed protocol")
    details = {}
    settings = []
    for name in MODELS:
        manifest = root / "builds" / name / "build.json"
        log = read(manifest)
        require(log["input"] == engine(name)[1], "Source changed in " + name)
        for target in TARGETS:
            data = ledger.build_identity(exe(root, name, target))
            require(log["binaries"][target] == data, "New executable " + target)
            settings.append(data["observed_cmake"])
        details[name] = {
            "manifest": ledger.digest(manifest),
            "input": log["input"],
            "binaries": {k: v["sha256"] for k, v in log["binaries"].items()},
        }
    require(all(c == settings[0] for c in settings), "Differing CMake flags")
    return {
        "base": variants.SOURCE,
        "builds": details,
        "compile": settings[0],
        "start": ledger.digest(root / "start.json"),
        "scripts": sources(),
        "evidence": earlier(),
    }


def verified(root):
    meta = inspect(root)
    require(meta == read(root / "builds.json"), "Invalid build")
    return meta


def signature(data):
    return sha256(data).hexdigest()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("build", "check"))
    p.add_argument("name")
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    p.add_argument("--parallel", type=int, default=2, choices=range(1, 4))
    opt = p.parse_args()
    directory = ledger.location(opt.name, WORK)
    if opt.action == "build":
        build(directory, opt.jobs, opt.parallel)
    print(verified(directory)["compile"])
