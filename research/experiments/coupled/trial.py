"""R38a. Build, check, and run the model on a fixed grid. No audio IO."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import time

from research.framework import provenance as ledger, variant

HERE = Path(__file__).resolve().parent
PLAN = ledger.ROOT / "docs/rd07/coupled-plan.md"
BASE = "28792b5ffb145f3fac45e0058b59114240f156fc"
LAWS = ("midpoint", "secant", "half", "corrected")
LABELS = tuple(f"{w}{j}" for w, j in product("AB", range(len(LAWS))))
RATES = (44100, 48000, 88200, 96000, 192000)
NOTES = (21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108)


def grid():
    for midi, soft, bright, vel in product(range(21, 109), (0, 1), (0.5, 1.0, 1.5), (1, 8, 32, 76, 102, 127)):
        yield 44100, midi, vel, soft, bright
    for rate, midi, soft, vel in product(RATES[1:], NOTES, (0, 1), (1, 76, 127)):
        yield rate, midi, vel, soft, 1.0


def inputs():
    files = [
        HERE / f
        for f in (
            "CMakeLists.txt",
            "probe.cpp",
            "course.h",
            "felt.h",
            "check.cpp",
            "trial.py",
            "../material/hammer.h",
            "../material/solve.h",
        )
    ]
    return {p.name: ledger.digest(p) for p in [*files, PLAN]}


def output_files(folder, label):
    return [folder / f"{label}.{s}" for s in ("csv", "f64")]


def capture(folder, jobs):
    folder = folder.resolve()
    folder.mkdir(parents=True)
    source = variant.checkout(BASE, folder / "tree")
    code = inputs()
    args = ["cmake", "-S", str(HERE), "-B", "build", "-DCMAKE_BUILD_TYPE=Release", "-DREF=" + str(folder / "tree")]
    if os.name == "nt":
        args.extend(["-A", "x64"])
    program = folder / "build" / ("Release/coupled.exe" if os.name == "nt" else "coupled")
    commands = [
        args,
        ["cmake", "--build", "build", "--config", "Release"],
        ["ctest", "--test-dir", "build", "-C", "Release", "--output-on-failure", "--no-tests=error"],
    ]
    start = time.monotonic()
    with (folder / "compiler.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, cwd=folder, check=True, stdout=log, stderr=subprocess.STDOUT)
    binary = ledger.build_identity(program)
    if code != inputs():
        raise ValueError("Probe sources changed")
    ledger.write_new(
        folder / "build.json",
        dict(
            id="R38a",
            environment=ledger.environment(),
            jobs=jobs,
            source=source,
            code=code,
            commands=commands,
            executable=binary,
            elapsed=time.monotonic() - start,
        ),
    )

    def run(label):
        files = output_files(folder, label)
        if any(p.exists() for p in files) or ledger.digest(program) != binary["sha256"]:
            raise ValueError("Not a new run or changed binary")
        begun, now = ledger.timestamp(), time.monotonic()
        subprocess.run([str(program), *label, *[p.name for p in files]], cwd=folder, check=True)
        info = dict(
            name=label,
            started=begun,
            seconds=time.monotonic() - now,
            sha256={p.name: ledger.digest(p) for p in files},
        )
        if ledger.digest(program) != binary["sha256"] or code != inputs():
            raise ValueError("Trial changed")
        ledger.write_new(folder / f"{label}.json", info)
        print(label, info["seconds"], flush=True)
        return info

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        results = list(pool.map(run, LABELS))
    ledger.write_new(
        folder / "finish.json",
        dict(build=ledger.digest(folder / "build.json"), runs=results, wall=time.monotonic() - start),
    )


def verified(folder):
    build = folder / "build.json"
    data = json.loads(build.read_bytes())
    finish = json.loads((folder / "finish.json").read_bytes())
    if not (
        data["id"] == "R38a"
        and data["source"]["commit"] == BASE
        and inputs() == data["code"]
        and ledger.digest(build) == finish["build"]
    ):
        raise ValueError("Different build or plan")
    for label, run in zip(LABELS, finish["runs"], strict=True):
        files = output_files(folder, label)
        if not (
            run["name"] == label
            and run == json.loads((folder / f"{label}.json").read_bytes())
            and run["sha256"] == {p.name: ledger.digest(p) for p in files}
        ):
            raise ValueError("Trials changed")
    return dict(build=data, finish=finish)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, default=2, choices=range(1, 9))
    a = parser.parse_args()
    capture(a.folder, a.jobs)
    verified(a.folder)
