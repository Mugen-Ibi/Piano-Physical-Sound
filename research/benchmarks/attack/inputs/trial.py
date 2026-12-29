"""R41f. Exchange the same million binary32 contacts and the observed power calls."""

import argparse
import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))

from research.benchmarks.attack.edges import check as old
from research.framework import provenance as ledger

require = old.require
OUT = ROOT / "artifacts/rd07/fp41/inputs"
HOSTS = ("win", "linux")
CATEGORIES = {"generate": 28, "solve": 72, "feed": 24}
N = 1000000


def source():
    files = ["channel.cpp", "channel.h", "main.inc", "trial.py", "plan.md", "report.py"]
    upstream = ["check.py", "edges.cpp", "api.h", "CMakeLists.txt"]
    return {
        "base": old.BASE,
        "tools": old.TOOLS,
        "files": {
            p.relative_to(ROOT).as_posix(): ledger.digest(p)
            for p in [*(HERE / n for n in files), *(old.HERE / n for n in upstream)]
        },
    }


def name(folder):
    require(re.fullmatch("[a-zA-Z0-9_-]+", folder), "New local folder name required")
    return OUT / folder


def unit(folder):
    """Only the observed copy receives a recorder. Base and first are R41c code."""
    path = folder / "build"
    src = folder / "unit"
    path.mkdir(parents=True)
    src.mkdir()
    old.prepare(path)
    original = (path / "base.h").read_text(encoding="utf8")
    body = original[
        original.index("template <bool trace") : original.index(
            "static inline float solveContact(const Contact &input) {"
        )
    ]
    body = old.replace(
        body,
        "solveContact(const Contact &input, ContactTrace &stats)",
        "observed(const Contact &input, ContactTrace &stats, Channel &channel)",
    )
    body = old.replace(body, "std::pow(", "channel.power(")
    old.put(path / "observed.h", "namespace piano::physics {\n" + body + "}\n")
    # Retain the original generator and flags from the last edge checks.
    edges = (old.HERE / "edges.cpp").read_text(encoding="utf8")
    main = (
        edges[: edges.index("// Sweep the representable")].rstrip()
        + "\n}\n"
        + (HERE / "main.inc").read_text(encoding="utf8")
    )
    old.put(src / "edges.cpp", main)
    cmake = (old.HERE / "CMakeLists.txt").read_text(encoding="utf8")
    old.put(src / "CMakeLists.txt", old.replace(cmake, '"\u0024{CMAKE_BINARY_DIR}/mutant.cpp"', "channel.cpp"))
    for p in (old.HERE / "api.h", HERE / "channel.h", HERE / "channel.cpp"):
        (src / p.name).write_bytes(p.read_bytes())


def generated(folder):
    files = [p for p in (folder / "build").iterdir() if p.suffix in (".inc", ".cpp", ".h")]
    return {p.relative_to(folder).as_posix(): ledger.digest(p) for p in [*files, *(folder / "unit").iterdir()]}


def exe(host, width):
    return f"build/Release/edges_{width}.exe" if host == "win" else f"build/edges_{width}"


def native():
    require(sys.platform in ("win32", "linux"), "Unknown participant")
    return HOSTS[sys.platform != "win32"]


def build(root):
    host = native()
    folder = root / host
    folder.mkdir(parents=True)
    plan = source()
    unit(folder)
    args = ["-A", "x64"] if host == "win" else ["-DCMAKE_BUILD_TYPE=Release"]
    commands = [
        ["cmake", "-S", "unit", "-B", "build", *args],
        ["cmake", "--build", "build", "--config", "Release", "--parallel", "1"],
    ]
    stamp = {
        "start": ledger.timestamp(),
        "host": ledger.environment(),
        "platform": platform.platform(),
        "steps": commands,
    }
    with (folder / "build.log").open("xb") as dest:
        for c in commands:
            subprocess.run(c, cwd=folder, stdout=dest, stderr=subprocess.STDOUT, check=True)
    binaries = {w: ledger.build_identity(folder / exe(host, w)) for w in old.WIDTHS}
    require(source() == plan, "Changed sources")
    ledger.write_new(
        folder / "origin.json",
        {
            "inputs": plan,
            "generated": generated(folder),
            "commands": stamp,
            "binaries": binaries,
            "log": ledger.digest(folder / "build.log"),
        },
    )
    execute(root, "generate")


def read(p):
    return json.loads(p.read_bytes())


def origin(root, host):
    folder = root / host
    data = read(folder / "origin.json")
    require(
        data["inputs"] == source()
        and data["log"] == ledger.digest(folder / "build.log")
        and data["generated"] == generated(folder),
        "Source mismatch",
    )
    for w in old.WIDTHS:
        require(ledger.digest(folder / exe(host, w)) == data["binaries"][w]["sha256"], "Different executable")
    return data


def streams(action, host, width):
    cross = HOSTS[host == "win"]
    for generator in HOSTS if action != "generate" else (host,):
        key = generator + "-" + width
        entry = f"{generator}/generate/{key}.bin"
        args = [entry] if action != "generate" else []
        if action == "feed":
            args.append(f"{cross}/solve/{key}.bin")
        target = f"{host}/{action}/{key}.bin"
        yield key, [f"{host}/{exe(host, width)}", action, *args, target]


def record(root, action, host):
    folder = root / host / action
    data = read(folder / "done.json")
    require(ledger.digest(root / host / "origin.json") == data["origin"], "Changed build")
    entries = data["entries"]
    expected = dict(item for w in old.WIDTHS for item in streams(action, host, w))
    require(expected.keys() == entries.keys(), "Missing run")
    for key, cmd in expected.items():
        row = entries[key]
        require(
            row["command"] == cmd and row["inputs"] == {p: ledger.digest(root / p) for p in cmd[2:-1]},
            "Changed command or input",
        )
        path = root / cmd[-1]
        require(
            path.stat().st_size == CATEGORIES[action] * N and ledger.digest(path) == row["output"],
            "Changed output",
        )
        require(row["message"] == ("compared 0 observed 0" if action == "solve" else ""), "Observer mismatch")
    return data


def execute(root, action):
    host = native()
    local = origin(root, host)
    if action != "generate":
        for part in HOSTS:
            require(origin(root, part)["generated"] == local["generated"], "Environment source mismatch")
            record(root, "generate", part)
            if action == "feed":
                record(root, "solve", part)
    target = root / host / action
    target.mkdir()
    start = {"origin": ledger.digest(root / host / "origin.json"), "time": ledger.timestamp()}
    ledger.write_new(target / "start.json", start)
    entries = {}
    for width in old.WIDTHS:
        for key, cmd in streams(action, host, width):
            require(not (root / cmd[-1]).exists(), "New file required")
            inputs = {p: ledger.digest(root / p) for p in cmd[2:-1]}
            before = time.perf_counter()
            done = subprocess.run(
                [root / cmd[0], *cmd[1:]], check=True, cwd=root, capture_output=True, text=True
            )
            elapsed = time.perf_counter() - before
            require(not done.stderr, done.stderr)
            digest = ledger.digest(root / cmd[-1])
            entries[key] = {
                "command": cmd,
                "seconds": elapsed,
                "inputs": inputs,
                "output": digest,
                "message": done.stdout.strip(),
            }
            print(action, host, key, digest[:12], done.stdout.strip(), flush=True)
    ledger.write_new(target / "done.json", start | {"entries": entries, "end": ledger.timestamp()})
    record(root, action, host)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("build", "solve", "feed"))
    p.add_argument("folder")
    args = p.parse_args()
    dest = name(args.folder)
    if args.action == "build":
        build(dest)
    else:
        execute(dest, args.action)
