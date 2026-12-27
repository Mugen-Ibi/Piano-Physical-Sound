"""Build human-readable C++ observers of an isolated engine in a separate project.

Each project owns its observer source, CMake recipe, input and outputs.
Callers choose the executable names and the ordered output suffixes.
"""

import json
import os
import subprocess
import time
from hashlib import sha256
from pathlib import Path

from . import provenance as ledger
from . import variant


def identity(folder, scripts, sources, stimulus, label):
    build = variant.identity(folder)
    build.pop("changes")
    return {
        "id": label,
        "engine": build,
        "driver": ledger.digest(__file__),
        "scripts": {Path(p).resolve().relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in scripts},
        "generated": {k: sha256(v).hexdigest() for k, v in sources.items()},
        "input": sha256(stimulus).hexdigest(),
    }


def program(root, name):
    exe = Path("Release") / (name + ".exe") if os.name == "nt" else Path(name)
    return root / "build" / exe


def run(folder, target, scripts, sources, stimulus, label, outputs, jobs):
    start = time.monotonic()
    current = identity(folder, scripts, sources, stimulus, label)
    target = target.resolve()
    target.mkdir(parents=True)
    for relative, data in {**sources, "grid.txt": stimulus}.items():
        path = target / relative
        if path.resolve().parent != target:
            raise ValueError("Use a flat observation project")
        with path.open("xb") as stream:
            stream.write(data)
    configure = [
        "cmake",
        "-S",
        ".",
        "-B",
        "build",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DREF=" + str((folder / "source/engine").resolve()),
    ]
    if os.name == "nt":
        configure.extend(["-A", "x64"])
    commands = [configure, ["cmake", "--build", "build", "--config", "Release", "--parallel", str(jobs)]]
    ledger.write_new(
        target / "start.json",
        {
            "design": current,
            "commands": commands,
            "targets": outputs,
            "started": ledger.timestamp(),
            "host": ledger.environment(),
        },
    )
    results = {}
    with (target / "compiler.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, cwd=target, stdout=log, stderr=subprocess.STDOUT, check=True)
        for name, entries in outputs.items():
            path = program(target, name)
            binary = ledger.build_identity(path)
            files = [target / f for f in entries]
            if any(f.exists() or f.resolve().parent != target for f in files):
                raise ValueError("Unsafe or previously used output")
            subprocess.run([path, *files], input=stimulus, cwd=target, stdout=log, stderr=log, check=True)
            if ledger.digest(path) != binary["sha256"]:
                raise ValueError("Changed binary")
            results[name] = {"binary": binary, "files": {f.name: ledger.digest(f) for f in files}}
    if current != identity(folder, scripts, sources, stimulus, label):
        raise ValueError("Changed measurements")
    ledger.write_new(
        target / "finish.json",
        {
            "start": ledger.digest(target / "start.json"),
            "outputs": results,
            "elapsed": time.monotonic() - start,
        },
    )


def verify(folder, target, scripts, sources, stimulus, label, outputs):
    info = json.loads((target / "start.json").read_bytes())
    record = json.loads((target / "finish.json").read_bytes())
    if (
        info["design"] != identity(folder, scripts, sources, stimulus, label)
        or record["start"] != ledger.digest(target / "start.json")
        or info["targets"] != outputs
        or set(record["outputs"]) != set(outputs)
    ):
        raise ValueError("Unexpected observation or setup")
    for relative, data in {**sources, "grid.txt": stimulus}.items():
        if (target / relative).read_bytes() != data:
            raise ValueError("Changed observer project")
    for name, entries in outputs.items():
        match = record["outputs"][name]
        if match["binary"]["sha256"] != ledger.digest(program(target, name)) or match["files"] != {
            k: ledger.digest(target / k) for k in entries
        }:
            raise ValueError("Observation changed")
    return {"start": info, "result": record}
