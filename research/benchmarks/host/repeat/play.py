"""R41j. Play the fixed case list through archived hosts, using the local ABI-1 libraries."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from hashlib import sha256
from pathlib import Path

from research.benchmarks.host import signals
from research.framework import provenance as ledger
from research.framework import variant

from . import cases

HERE = Path(__file__).resolve().parent
PARENT = "343395634626770e59993156249754617a36f763"
PLAN = ledger.ROOT / "docs/rd07/repeat-platform-plan.md"
DIGESTS = {
    "win": "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c",
    "linux": "7467b2636609b0c655da97ee6bc070ef3ec62d3be6e301e5b8c2552320a1c135",
}
require = signals.require


def load(path):
    return json.loads(path.read_bytes())


def source(prior, platform):
    base = prior / (platform + "1")
    record = base / "run"
    checked = record / "summary.json"
    require(ledger.digest(checked) == DIGESTS[platform], "Changed R41d record")
    summary = load(checked)
    inputs = summary["start"]["inputs"]
    require(
        summary["source"] == PARENT and inputs["host"]["source"] == signals.sources(), "Changed original runner"
    )
    trace = record / "3-base.bin"
    require(ledger.digest(trace) == summary["end"]["files"][trace.name], "Changed R41d trace")
    directory = base / "engines/base"
    manifest = directory / "finish.json"
    require(ledger.digest(manifest) == inputs["models"]["models"]["base"]["manifest"], "Changed build record")
    finish = load(manifest)
    # The .so link belongs to WSL. Offline verification on Windows reads its
    # recorded, versioned target directly. A local run checks the link too.
    binary = (directory / finish["path"]).with_name(finish["binary"]["file"])
    require(
        binary.resolve().is_relative_to(directory.resolve())
        and ledger.digest(binary) == inputs["models"]["models"]["base"]["binary"],
        "Original library changed",
    )
    return binary, trace


def runner_source():
    content = (signals.HERE / "contract.cpp").read_text(encoding="utf8")
    anchor = "void transitions("
    require(content.count(anchor) == 1, "Wrong runner template")
    return content[: content.index(anchor)] + (HERE / "main.inc").read_text(encoding="utf8")


def scripts():
    return {
        "plan": ledger.digest(PLAN),
        "host": signals.sources(),
        "files": {s: ledger.digest(HERE / s) for s in ("cases.py", "main.inc", "play.py")},
    }


def collect(prior, folder, platform):
    binary, _ = source(prior, platform)
    base = prior / (platform + "1") / "engines/base"
    require(binary.resolve() == variant.verify(base).resolve(), "R41d model not verified")
    data = folder / platform
    data.mkdir(parents=True)
    src = data / "src"
    src.mkdir()
    (src / "contract.cpp").write_text(runner_source(), encoding="utf8", newline="\n")
    (src / "CMakeLists.txt").write_bytes((signals.HERE / "CMakeLists.txt").read_bytes())
    with (data / "control.bin").open("xb") as f:
        f.write(cases.encode())
    cmake = [
        "cmake",
        "-S",
        "src",
        "-B",
        "build",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DATELIER_INCLUDE=" + str((base / "source/engine/include").resolve()),
    ]
    if os.name == "nt":
        cmake += ["-A", "x64"]
    commands = [
        cmake,
        ["cmake", "--build", "build", "--config", "Release", "--target", "host_probe", "-j", "2"],
    ]
    ledger.write_new(
        data / "start.json",
        {
            "system": ledger.environment(),
            "started": ledger.timestamp(),
            "commands": commands,
            "scripts": scripts(),
            "parent": DIGESTS[platform],
            "library": ledger.digest(binary),
            "events": ledger.digest(data / "control.bin"),
        },
    )
    with (data / "build.log").open("xb") as log:
        for cmd in commands:
            subprocess.run(cmd, cwd=data, stdout=log, stderr=subprocess.STDOUT, check=True)
    runner = signals.executable(data)
    ledger.write_new(
        data / "compiled.json", {"identity": ledger.build_identity(runner), "time": ledger.timestamp()}
    )
    with (
        (data / "control.bin").open("rb") as inp,
        (data / "captures.bin").open("xb") as out,
        (data / "stderr.log").open("xb") as log,
    ):
        subprocess.run(
            [runner.resolve(), binary.resolve()],
            cwd=data,
            stdin=inp,
            stdout=out,
            stderr=log,
            timeout=1800,
            check=True,
        )
    ledger.write_new(
        data / "end.json", {"finished": ledger.timestamp(), "evidence": evidence(prior, folder, platform)}
    )


def evidence(prior, folder, platform):
    binary, trace = source(prior, platform)
    data = folder / platform
    control = cases.encode()
    start = load(data / "start.json")
    require(
        start["scripts"] == scripts()
        and start["parent"] == DIGESTS[platform]
        and start["library"] == ledger.digest(binary)
        and start["events"] == sha256(control).hexdigest(),
        "Experiment changed",
    )
    require(
        (data / "stderr.log").stat().st_size == 0 and (data / "control.bin").read_bytes() == control,
        "Bad input or stderr",
    )
    require(
        (data / "src/contract.cpp").read_bytes() == runner_source().encode()
        and ledger.digest(data / "src/CMakeLists.txt") == signals.sources()["CMakeLists.txt"],
        "Wrong replay source",
    )
    exe = "Release/host_probe.exe" if platform == "win" else "host_probe"
    require(
        load(data / "compiled.json")["identity"]["sha256"] == ledger.digest(data / "build" / exe),
        "Host executable changed",
    )
    original = cases.sentinels(trace)
    hashes = sha256()
    with (data / "captures.bin").open("rb") as stream:
        for _, _, digest in cases.capture(stream, original):
            hashes.update(bytes.fromhex(digest))
    return {
        "files": {
            p: ledger.digest(data / p) for p in ("start.json", "compiled.json", "control.bin", "captures.bin")
        },
        "histories": hashes.hexdigest(),
        "prior": {str(k): v for k, v in original.items()},
    }


def verify(prior, folder, platform):
    record = evidence(prior, folder, platform)
    require(record == load(folder / platform / "end.json")["evidence"], "Changed result")
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["record", "verify"])
    p.add_argument("prior", type=Path)
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    platform = "win" if os.name == "nt" else "linux"
    if args.action == "record":
        collect(args.prior, args.folder, platform)
    print(verify(args.prior, args.folder, platform))
