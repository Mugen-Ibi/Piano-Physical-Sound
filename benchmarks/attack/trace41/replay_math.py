"""R41k. Replay selected inputs and compare one-ULP changes in pow results."""
from __future__ import annotations

import argparse
import os
import subprocess
import struct

from . import collect as c

require = c.require
WORDS = struct.Struct("<8I")
EVENTS = (("linux", "win", 500), ("win", "linux", 2668))


def cases(root):
    manifest = []
    for origin, receiver, t in EVENTS:
        data = []
        for name, mode in ((origin, "base"), (receiver, "cross")):
            folder = root / "seed" / name / mode
            require(c.sha(folder / "observed.bin") == c.load(folder / "done.json")["files"]["observed.bin"],
                    "changed observation")
            data.append((folder / "observed.bin").read_bytes())
        for width in range(2):
            start = 56 * c.STEPS * width
            for p in range(start + 28, start + 56 * t, 56):
                require(data[0][p:p + 4] == data[1][p:p + 4], "earlier force change")
            x, y = (WORDS.unpack_from(z, start + 56 * t) for z in data)
            require(x[:7] == y[:7] and abs(x[7] - y[7]) == 1, "different contact inputs")
            manifest.append(dict(origin=origin, receiver=receiver, frame=t, width=width + 1,
                                 inputs=list(x[:7]), expected={origin: x[7], receiver: y[7]}))
    return manifest


def sources():
    return {name: c.sha(c.HERE / name) for name in ("math.cpp", "math-plan.md", "replay_math.py")}


def build(root):
    folder = root / "math" / c.OS
    folder.mkdir(parents=True)
    tmp = folder / "tmp"
    tmp.mkdir()
    for key in ("TMPDIR", "TMP", "TEMP"):
        os.environ[key] = str(tmp)
    engine = root / c.OS / "source/engine"
    original = c.variant.git("show", c.REV + ":engine/numerics/contact.h").decode("utf8")
    require(original == c.source(engine / "numerics/contact.h"), "wrong solver")
    shadow = c.replace(original, "namespace piano::physics {", "namespace inspect {")
    shadow = c.replace(shadow, "std::pow(", "capture(")
    files = {"original.h": original, "shadow.h": shadow, "contract.cpp": c.source(c.HERE / "math.cpp"),
             "CMakeLists.txt": c.source(c.signals.HERE / "CMakeLists.txt")}
    for name, value in files.items():
        (folder / name).write_bytes(value.encode())
    rows = cases(root)
    (folder / "cases.bin").write_bytes(b"".join(struct.pack("<7I", *r["inputs"]) for r in rows))
    jobs = [
        ["cmake", "-S", ".", "-B", "build", "-DCMAKE_BUILD_TYPE=Release",
         "-DATELIER_INCLUDE=" + str(engine / "include")] + (["-A", "x64"] if c.OS == "win" else []),
        ["cmake", "--build", "build", "--config", "Release", "--target", "host_probe", "-j", "1"]]
    c.write(folder / "start.json", dict(code=sources(), cases=rows, jobs=jobs,
            files={name: c.sha(folder / name) for name in [*files, "cases.bin"]}))
    with (folder / "build.log").open("xb") as f:
        for cmd in jobs:
            subprocess.run(cmd, cwd=folder, stdout=f, stderr=subprocess.STDOUT, check=True)
    host = c.signals.executable(folder)
    with (folder / "rows.txt").open("xb") as f:
        subprocess.run([host], cwd=folder, stdout=f, check=True)
    c.write(folder / "done.json", dict(start=c.sha(folder / "start.json"), binary=c.ledger.build_identity(host),
            rows=c.sha(folder / "rows.txt")))


def read(root, osname, events):
    folder = root / "math" / osname
    s, d = [c.load(folder / name) for name in ("start.json", "done.json")]
    binary = d["binary"]
    host = folder / "build" / binary["binary_subdirectory"] / binary["file"]
    require(s["code"] == sources() and d["start"] == c.sha(folder / "start.json") and
            s["cases"] == events and all(c.sha(folder / name) == v for name, v in s["files"].items()) and
            binary["sha256"] == c.sha(host) and c.sha(folder / "rows.txt") == d["rows"], "changed replay")
    rows = []
    for line in (folder / "rows.txt").read_text().splitlines():
        force, n, *values = map(int, line.split())
        require(1 <= n <= 7 and len(values) == n * 5, "replay size")
        rows.append(dict(force=force, calls=[values[3 * j:3 * j + 3] for j in range(n)],
                         altered=[values[3 * n + 2 * j:3 * n + 2 * j + 2] for j in range(n)]))
    require(len(rows) == len(events), "missing rows")
    return rows


def report(root):
    events = cases(root)
    win = read(root, "win", events)
    linux = read(root, "linux", events)
    for event, a, b in zip(events, win, linux):
        require(event["expected"] == dict(win=a["force"], linux=b["force"]), "solver mismatch")
        i = next(j for j, (x, y) in enumerate(zip(a["calls"], b["calls"])) if x != y)
        x, y = a["calls"][i], b["calls"][i]
        require(x[:2] == y[:2] and abs(x[2] - y[2]) == 1, "pow arguments or distance")
        event.update(iteration=i + 1, args=x[:2], win=x[2], linux=y[2],
                     win_with_linux=a["altered"][i][int(y[2] > x[2])],
                     linux_with_win=b["altered"][i][int(x[2] > y[2])])
        require(event["win_with_linux"] == b["force"] and event["linux_with_win"] == a["force"], "exchange")
    return dict(events=events, evidence={o: c.sha(root / "math" / o / "done.json") for o in c.PRIOR})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("mode", choices=("build", "report", "verify"))
    args = parser.parse_args()
    root = c.ledger.location(args.name, c.ROOT)
    if args.mode == "build":
        build(root)
    else:
        result = report(root)
        path = root / "math/summary.json"
        if args.mode == "report":
            c.write(path, result)
        require(result == c.load(path), "recount")
        print(c.sha(path))
