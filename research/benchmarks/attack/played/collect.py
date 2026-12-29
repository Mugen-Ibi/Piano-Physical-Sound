"""Build and run R41i in private source copies with the R41d ABI fixture."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
from dataclasses import asdict
from pathlib import Path

from research.benchmarks.host import signals
from research.framework import provenance as ledger
from research.framework import variant

HERE = Path(__file__).resolve().parent
PLAN = ledger.ROOT / "docs/rd07/played-contact-plan.md"
ENGINE = "343395634626770e59993156249754617a36f763"
WINDOWS = "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c"
SUITES = 2, 3
require = signals.require


def load(path):
    return json.loads(path.read_bytes())


def text(path):
    return path.read_text(encoding="utf8")


def replace(source, old, new):
    require(source.count(old) == 1 and old != new, f"Bad anchor: {old}")
    return source.replace(old, new)


def changes():
    lines = text(HERE / "capture.inc")
    include = '#include "atelier/atelier.h"'
    scope = "namespace piano::physics {"
    anchor = "        const float force = solveContact(input);"
    return [
        variant.Edit("api/atelier.cpp", include, include + "\n" + lines),
        variant.Edit(
            "physics/strings.cpp", scope, scope + "\nvoid playedCapture(const Contact &, float, unsigned);"
        ),
        variant.Edit(
            "physics/strings.cpp", anchor, anchor + "\n        playedCapture(input, force, unsigned(midi));"
        ),
    ]


def shadow():
    """Record the exit path when replaying a saved input after process()."""
    s = variant.git("show", ENGINE + ":engine/numerics/contact.h").decode("utf8")
    s = replace(s, "namespace piano::physics {", "namespace played {")
    s = s.replace("// namespace piano::physics", "// namespace played")
    s = replace(s, "int iterations{}, stalls{};", "int iterations{}, stalls{}; unsigned reason{};")
    s = replace(s, "if (midpoint > 0) {", "if (midpoint > 0) {\n        stats.reason = 4;")
    s = replace(
        s,
        "if (std::abs(residual) < .00002f)\n                break;",
        "if (std::abs(residual) < .00002f) { stats.reason = 1; break; }",
    )
    s = replace(
        s,
        "if (candidate == force || hi == lo)\n                break;",
        "if (candidate == force || hi == lo) { stats.reason = candidate == force ? 2u : 3u; break; }",
    )
    return s


def driver():
    s = text(signals.HERE / "contract.cpp")
    s = replace(s, "#include <vector>", '#include <vector>\n#include "played.h"')
    s = replace(
        s,
        "#undef ATELIER_SYMBOL",
        '#undef ATELIER_SYMBOL\n    played::Read observer = get<played::Read>("playedRead");',
    )
    call = "        ok(api.process(engine, pcm.data(), n, scheduled.data(), U(scheduled.size())));\n        verifyHost();"
    s = replace(s, call, call + "\n        played::collect(api.observer, id, phase, n);\n        verifyHost();")
    s = replace(
        s,
        'require(std::fflush(stdout) == 0, "flush");',
        'played::done();\n    require(std::fflush(stdout) == 0, "flush");',
    )
    return s


def fixture():
    return {
        "shadow.h": shadow(),
        "contract.cpp": driver(),
        "played.h": text(HERE / "played.h"),
        "CMakeLists.txt": text(signals.HERE / "CMakeLists.txt"),
    }


def resources():
    return {
        "sources": {n: ledger.digest(HERE / n) for n in ("collect.py", "capture.inc", "played.h")},
        "plan": ledger.digest(PLAN),
        "host": signals.sources(),
        "builder": ledger.digest(variant.__file__),
        "source": ENGINE,
    }


def configure(folder):
    require(os.name == "nt", "The capture export and build are for Windows")
    folder.mkdir(parents=True)
    ledger.write_new(
        folder / "start.json",
        {"inputs": resources(), "system": ledger.environment(), "started": ledger.timestamp()},
    )
    variant.build(folder / "instrumented", ENGINE, changes(), jobs=2)
    src = folder / "driver"
    src.mkdir()
    for name, contents in fixture().items():
        with (src / name).open("x", encoding="utf8", newline="\n") as f:
            f.write(contents)
    include = folder / "instrumented/source/engine/include"
    commands = [
        [
            "cmake",
            "-S",
            "driver",
            "-B",
            "host/build",
            "-DCMAKE_BUILD_TYPE=Release",
            "-A",
            "x64",
            "-DATELIER_INCLUDE=" + str(include.resolve()),
        ],
        ["cmake", "--build", "host/build", "--config", "Release", "--target", "host_probe", "-j", "2"],
    ]
    with (folder / "host.log").open("xb") as f:
        for cmd in commands:
            subprocess.run(cmd, cwd=folder, check=True, stdout=f, stderr=subprocess.STDOUT)
    ledger.write_new(
        folder / "compiled.json",
        {"inputs": identity(folder), "commands": commands, "finish": ledger.timestamp()},
    )


def identity(folder):
    stamp = variant.identity(folder / "instrumented")
    require(
        stamp["source"]["commit"] == ENGINE and stamp["changes"] == list(map(asdict, changes())), "Wrong edits"
    )
    require(load(folder / "start.json")["inputs"] == resources(), "Observer changed")
    src = folder / "driver"
    files = fixture()
    require(
        {p.name for p in src.iterdir()} == set(files)
        and all((src / k).read_bytes() == v.encode() for k, v in files.items()),
        "Host changed",
    )
    host = signals.executable(folder / "host")
    return {
        "start": ledger.digest(folder / "start.json"),
        "source": stamp["source"],
        "manifest": stamp["finish_sha256"],
        "patch": stamp["patch_sha256"],
        "host": ledger.build_identity(host),
        "library": ledger.build_identity(variant.verify(folder / "instrumented")),
        "files": {n: ledger.digest(src / n) for n in files},
    }


def require_baseline(original, suite):
    prior = original / "summary.json"
    binary = original / f"{suite}-base.bin"
    require(ledger.digest(prior) == WINDOWS, "Different prior capture")
    report = load(prior)
    require(
        report["source"] == ENGINE and report["start"]["inputs"]["host"]["source"] == signals.sources(),
        "Prior ABI host changed",
    )
    require(ledger.digest(binary) == report["end"]["files"][binary.name], "Wrong prior binary")
    return binary


def observe(folder, original):
    program = signals.executable(folder / "host").resolve()
    dll = variant.verify(folder / "instrumented").resolve()
    require(identity(folder) == load(folder / "compiled.json")["inputs"], "Different observation build")
    run = folder / "run"
    run.mkdir()
    ledger.write_new(
        run / "start.json",
        {
            "started": ledger.timestamp(),
            "compiled": ledger.digest(folder / "compiled.json"),
            "prior": WINDOWS,
            "system": ledger.environment(),
        },
    )
    for suite in SUITES:
        require_baseline(original, suite)
        work = run / str(suite)
        work.mkdir()
        with (work / "abi.bin").open("xb") as raw, (work / "stderr.log").open("xb") as log:
            subprocess.run(
                [program, dll, str(suite)], stdout=raw, stderr=log, cwd=work, check=True, timeout=600
            )
        validate_capture(folder, original, suite)
    ledger.write_new(run / "done.json", {"finished": ledger.timestamp(), "result": evidence(folder, original)})


def validate_capture(folder, original, suite):
    work = folder / "run" / str(suite)
    abi = work / "abi.bin"
    binary = require_baseline(original, suite)
    require(abi.read_bytes() == binary.read_bytes(), "Observation changed ABI trace")
    require(
        (work / "stderr.log").stat().st_size == 0 and (work / "played.txt").stat().st_size > 0,
        "Incomplete observer",
    )
    return {f: ledger.digest(work / f) for f in ("abi.bin", "played.txt", "stderr.log")}


def evidence(folder, original):
    require(identity(folder) == load(folder / "compiled.json")["inputs"], "Build changed")
    start = folder / "run/start.json"
    require(
        load(start)["compiled"] == ledger.digest(folder / "compiled.json") and load(start)["prior"] == WINDOWS,
        "Wrong build",
    )
    return {
        "start": ledger.digest(start),
        "runs": {str(s): validate_capture(folder, original, s) for s in SUITES},
    }


def verify(folder, original):
    result = evidence(folder, original)
    require(load(folder / "run/done.json")["result"] == result, "Record changed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("build", "record", "verify"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("original", type=Path)
    args = parser.parse_args()
    if args.mode == "build":
        configure(args.folder)
        print(identity(args.folder)["manifest"])
    else:
        if args.mode == "record":
            observe(args.folder, args.original)
        print(verify(args.folder, args.original))
