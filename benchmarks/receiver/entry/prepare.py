"""A10j. Bind the numerical results to a six-object, two-parent timing study."""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import prelude as previous
import prelude_report as old_report

from research.experiments.receiver.entry import causality, models, proof

ledger, require = previous.ledger, previous.require
PLAN = previous.ROOT / "docs/architecture/entry-timing-plan.md"
NATIVE = previous.NATIVE
PARENTS = ("base", "direct36")
SMOKE = (
    "repeat",
    "fall",
    "charged",
    "sweep",
    "entry",
    "entry0",
    "entryL",
    "many0",
    "many17",
    "manyL",
    "warm0",
    "warm17",
    "warmL",
)
ACTIVE = ("open", "open_cc", "repeat", "half", "fall", "after", "warm0", "warm17", "warmL")
TAGS = ("P", "E", "D0", "T0", "T1", "D1")
MODES = ("preflight", "formal")


def read(p):
    return json.loads(p.read_bytes())


def reference(root):
    check = proof.report(root)
    cause = causality.analyze_public(root)
    require(
        check == read(root / "entry/summary.json") and cause == read(root / "causality.json")["public"],
        "Recheck A10i",
    )
    for parent, entry, lab in models.FAMILIES:
        for index in range(2):
            panel = check["panels"][parent + "/" + str(index)]
            require(
                panel["different"] == 0 and panel["cases"] == 264 and panel["group"] == [parent, entry, lab],
                "Current production or lab state differs",
            )
        require(cause["records"][entry]["different_from_" + parent] == 0, "Public rendering differs")
    dlls, hashes = models.instruments(root)
    files = {}
    for a, b, c in models.FAMILIES:
        files.update({a + "_" + k + ".dll": dlls[v] for k, v in zip(("P", "E", "lab"), (a, b, c), strict=True)})
    return files, {
        "source": models.SOURCE,
        "entry": ledger.digest(root / "entry/summary.json"),
        "causality": ledger.digest(root / "causality.json"),
        "engines": hashes,
        "holds": check["holds"],
        "other_checks": cause["holds"],
    }


def inputs(rows):
    require(len({g["id"] for g in rows}) == len(rows) == 336, "Entry coverage")
    previous.inputs(rows[:208])
    base = {r["id"].removesuffix("entry"): r for r in rows[:208] if r["case"] == "entry"}
    require(len(base) == 16, "Entry grid")
    for row in rows[208:]:
        case = row["case"]
        require(case in SMOKE[5:] and row["id"].endswith(case), "Different schedule")
        old = base[row["id"].removesuffix(case)]
        before = [[0, 3, 64, 127]]
        keys = range(21, 109)
        if case.startswith("warm"):
            before.extend([0, 1, k, 100] for k in keys)
        if case.startswith("entry"):
            keys = [60]
        offset = row["n"] - 1 if case.endswith("L") else 17 if case.endswith("17") else 0
        ev = [[128 * row["n"] + offset, 1, k, 100] for k in keys]
        require(
            row == (old | {"case": case, "id": row["id"], "before": before, "ev": ev}),
            "Different timing or event",
        )
    return rows


def files():
    return {
        "a10.py": previous.driver(),
        "probe.py": previous.original("probe.py"),
        "native.py": (HERE / "native.py").read_bytes(),
        **{"A10/" + n: previous.original("A10/" + n) for n in ("CMakeLists.txt", "replay.cpp")},
    }


def evidence(stage, mode):
    return {
        k: ledger.digest(stage / mode / k)
        for k in ("start.json", "runs.jsonl", "calls.bin", "empty.bin", "done.json")
    }


def signature(root, stage):
    require(__debug__, "Assertions required")
    dlls, prior = reference(root)
    for path, body in files().items():
        require((stage / path).read_bytes() == body, "Changed timer or staged program")
    for tag, path in dlls.items():
        require(ledger.digest(stage / tag) == ledger.digest(path), "Different DLL")
    paths = [
        __file__,
        HERE / "report.py",
        previous.__file__,
        old_report.__file__,
        PLAN,
        proof.__file__,
        causality.__file__,
    ]
    return {
        "id": "A10j",
        "cpu": 2,
        "seed": 10107,
        "prior": prior,
        "hardware": ledger.environment(),
        "scripts": {Path(p).relative_to(previous.ROOT).as_posix(): ledger.digest(p) for p in paths},
        "staged": {name: ledger.digest(stage / name) for name in (*files(), *dlls, "inputs.json", "build.log")},
        "timer": ledger.build_identity(stage / NATIVE),
    }


def audit(root, stage):
    data = signature(root, stage)
    require(data == read(stage / "lock.json"), "Different evidence")
    rows = inputs(read(stage / "inputs.json"))
    return rows


def invoke(stage, mode):
    subprocess.run([sys.executable, "-B", "-X", "utf8", "native.py", mode], cwd=stage, check=True)


def build(root, stage):
    dlls, _ = reference(root)
    stage.mkdir(parents=True)
    (stage / "A10").mkdir()
    for rel, content in files().items():
        with (stage / rel).open("xb") as f:
            f.write(content)
    for tag, p in dlls.items():
        shutil.copyfile(p, stage / tag)
    with (stage / "build.log").open("xb") as log:
        for cmd in (
            ["cmake", "-S", "A10", "-B", "A10/native", "-A", "x64"],
            ["cmake", "--build", "A10/native", "--parallel", "1", "--config", "Release"],
        ):
            subprocess.run(cmd, cwd=stage, stdout=log, stderr=log, check=True)
    invoke(stage, "inputs")
    ledger.write_new(stage / "lock.json", signature(root, stage))
    audit(root, stage)


def run(root, stage):
    require(
        all(os.environ.get(k) == "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")),
        "No extra math workers",
    )
    specs = audit(root, stage)
    ledger.write_new(
        stage / "start.json", {"clock": ledger.timestamp(), "lock": ledger.digest(stage / "lock.json")}
    )
    archives = {}
    for mode in MODES:
        invoke(stage, mode)
        archives[mode] = evidence(stage, mode)
        require(audit(root, stage) == specs, "Different experiment")
    ledger.write_new(
        stage / "done.json",
        {"files": archives, "start": ledger.digest(stage / "start.json"), "clock": ledger.timestamp()},
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("prepare", "check", "measure"))
    p.add_argument("root", type=Path)
    p.add_argument("stage", type=Path)
    p.add_argument("--exclusive", action="store_true")
    a = p.parse_args()
    if a.action == "prepare":
        build(a.root, a.stage)
    elif a.action == "check":
        print(len(audit(a.root, a.stage)), ledger.digest(a.stage / "lock.json"))
    else:
        require(a.exclusive, "Reserve the measurement slot first")
        run(a.root, a.stage)
