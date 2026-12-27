"""A10h: stage a new, immutable trial using A10 source snapshots and fresh engines."""

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from research.experiments.receiver import models
from research.framework import provenance as ledger

PARENT = HERE.parent / "tail"
SNAPSHOT = PARENT / "snapshot"
PLAN = ROOT / "docs/architecture/prelude-timing-plan.md"
VERSIONS = ("base", "rest", "direct36", "clock")
EXTRA = ("charged", "sweep", "entry")
SMOKE = ("repeat", "fall", *EXTRA)
SEED = 1073
CPU = 2
ORDERS = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
NATIVE = "A10/native/Release/a10.dll"
SETUP = """    if name in ('charged','sweep','entry'):
        before = [cc(127)]
    if name == 'entry':
        ev.append(on(60,128*n+17))
    if name == 'sweep':
        ev.extend(cc((0,48,84,127)[i//4%4],i*n+17) for i in range(0,calls,4))
"""


def require(cond, text):
    if not cond:
        raise ValueError(text)


def original(name):
    x = (SNAPSHOT / (name + ".in")).read_bytes()
    pins = json.loads((PARENT / "snapshot-sha256.json").read_bytes())
    require(sha256(x).hexdigest() == pins[name], f"Modified snapshot {name}")
    return x


def driver():
    raw = original("a10.py").decode().replace("\r\n", "\n")
    # Preserve the untouched native timer, encoding and measurement loop.
    raw = raw[: raw.index("def report(args):")] + raw[raw.index("if __name__=='__main__':") :]
    for old, new in [
        ("VARS=['base','clock36','sample36','off']", f"VARS={list(VERSIONS)!r}"),
        ("f32ccf6de9d8c4d16df9b05492e1e71bb0553101", models.REVISION),
        ("'idle_cc','open_cc']", "'idle_cc','open_cc'] + " + repr(list(EXTRA))),
        ("    ev.sort(key=lambda a:a[0])", SETUP + "    ev.sort(key=lambda a:a[0])"),
        ("groups})==160", "groups})==208"),
        ("160 input schedules", "208 input schedules"),
        ("P('engine.tar')", "P('builds.json')"),
        ("P('A10/restore.py')", "P('build.py')"),
        ("random.Random(910)", f"random.Random({SEED})"),
        ("for c in ('repeat','fall')", "for c in " + repr(SMOKE)),
        ("'smoke','run','report'", "'smoke','run'"),
        ("    elif a.command=='report':report(a)\n", ""),
    ]:
        require(raw.count(old) == 1, "Missing anchor " + old)
        raw = raw.replace(old, new)
    return raw.encode()


def files():
    return {
        "probe.py": original("probe.py"),
        "a10.py": driver(),
        "build.py": Path(__file__).read_bytes(),
        "A10/PLAN.md": PLAN.read_bytes(),
        **{"A10/" + n: original("A10/" + n) for n in ("CMakeLists.txt", "replay.cpp")},
    }


def instructions(stage, *args):
    subprocess.run([sys.executable, "-B", "-X", "utf8", "a10.py", *args], check=True, cwd=stage)


def inputs(data):
    require(len(data) == len({g["id"] for g in data}) == 208, "Wrong input count")
    path = HERE / "snapshot/c1-d1-portable.zip"
    require(
        ledger.digest(path) == "87122c1e67e9e7fd87f8335dd9e9cc84f9195b9aac5bed28a09db013747e81a4",
        "Unexpected A10d snapshot",
    )
    with zipfile.ZipFile(path) as z:
        expected = json.loads(z.read("d1/A10/inputs.json"))
    require(
        [g for g in data if g["case"] not in EXTRA] == expected and len(expected) == 160, "Changed old events"
    )
    for g in data:
        if g["case"] not in EXTRA:
            continue
        n = g["n"]
        ev = []
        if g["case"] == "entry":
            ev = [[128 * n + 17, 1, 60, 100]]
        if g["case"] == "sweep":
            ev = [[4 * j * n + 17, 3, 64, (0, 48, 84, 127)[j % 4]] for j in range(64)]
        require(
            g["warm"] == 8192 + g["phase"]
            and g["before"] == [[0, 3, 64, 127]]
            and g["calls"] == 256
            and g["ev"] == ev,
            "Invalid prelude",
        )


def engines(root):
    source = root / "engines"
    proof = root / "prelude/summary.json"
    old = json.loads(proof.read_bytes())
    require(old["id"] == "A10g" and set(old["results"]) == set(models.IDLE), "Missing A10g")
    for name, record in old["results"].items():
        require(
            record["parent"] == models.IDLE[name]
            and record["cases"] == 264
            and not record["changed"]
            and set(record["prefix"]) == {"full", "split", "packet"}
            and not any(record["prefix"].values()),
            "A10g discrepancy",
        )
    for filename, digest in old["evidence"].items():
        require(ledger.digest(proof.parent / filename) == digest, "A10g evidence changed")
    info = {"eligibility": ledger.digest(proof), "builder": ledger.digest(models.__file__)}
    for name in VERSIONS:
        binary = models.verify(source, name)
        require(ledger.digest(binary) == old["binaries"][name], "Different A10g engine")
        info[name] = {
            "library": ledger.digest(binary),
            "patch": ledger.digest(source / name / "model.patch"),
            "record": ledger.digest(source / name / "finish.json"),
        }
    return info


def audit(root, stage):
    meta = engines(root)
    for name, data in files().items():
        require((stage / name).read_bytes() == data, "Changed recorder " + name)
    for name in VERSIONS:
        require(ledger.digest(stage / (name + ".dll")) == meta[name]["library"], "Changed library")
        if name != "base":
            require(ledger.digest(stage / (name + ".diff")) == meta[name]["patch"], "Changed engine patch")
    require(json.loads((stage / "builds.json").read_bytes()) == meta, "Changed A10g association")
    directory = stage / "A10"
    lock = json.loads((directory / "lock.json").read_bytes())
    require(
        lock["git"] == models.REVISION
        and lock["orders"] == [list(q) for q in ORDERS]
        and lock["inputs"] == ledger.digest(directory / "inputs.json"),
        "Changed experiment",
    )
    required = {
        *files(),
        NATIVE,
        "builds.json",
        *(v + ".dll" for v in VERSIONS),
        *(v + ".diff" for v in VERSIONS[1:]),
    }
    require(
        {k.replace(chr(92), "/"): h for k, h in lock["files"].items()}
        == {name: ledger.digest(stage / name) for name in required},
        "Setup does not match lock",
    )
    spec = json.loads((directory / "inputs.json").read_bytes())
    inputs(spec)
    return lock, spec


def stage_trial(root, stage):
    meta = engines(root)
    stage.mkdir(parents=True)
    (stage / "A10").mkdir()
    for rel, data in files().items():
        with (stage / rel).open("xb") as fp:
            fp.write(data)
    for name in VERSIONS:
        shutil.copyfile(models.verify(root / "engines", name), stage / (name + ".dll"))
        if name != "base":
            shutil.copyfile(root / "engines" / name / "model.patch", stage / (name + ".diff"))
    ledger.write_new(stage / "builds.json", meta)
    with (stage / "build.log").open("xb") as log:
        for args in (
            ["-S", "A10", "-B", "A10/native", "-A", "x64"],
            ["--build", "A10/native", "--config", "Release", "--parallel", "1"],
        ):
            subprocess.run(["cmake", *args], check=True, cwd=stage, stdout=log, stderr=log)
    instructions(stage, "lock")
    audit(root, stage)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["prepare", "check", "measure"])
    p.add_argument("root", type=Path)
    p.add_argument("stage", type=Path)
    p.add_argument("--exclusive", action="store_true")
    arg = p.parse_args()
    if arg.mode == "prepare":
        stage_trial(arg.root, arg.stage)
    elif arg.mode == "check":
        audit(arg.root, arg.stage)
    else:
        from prelude_report import evidence, signature, verify

        require(arg.exclusive and __debug__, "Requires dedicated measurement slot")
        before = signature(arg.root, arg.stage)
        results = {}
        for command, target in (("smoke", "preflight"), ("run", "formal")):
            instructions(arg.stage, command, "--cpu", str(CPU), "--output", target)
            results[target] = verify(arg.root, arg.stage, target, detailed=False)["evidence"]
            require(before == signature(arg.root, arg.stage), "Changed setup")
        require(results == {key: evidence(arg.stage, key) for key in results}, "Changed capture")
        ledger.write_new(
            arg.stage / "done.json", {"ended": ledger.timestamp(), "inputs": before, "raw": results}
        )
