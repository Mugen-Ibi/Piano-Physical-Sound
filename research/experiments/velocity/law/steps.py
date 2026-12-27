"""Run the complete, unmodified dynamics test in a series of fixed configurations."""

import argparse
import json
import math
import os
import subprocess
import time
from itertools import product
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from . import models

HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"
SOFT = (0, 127, 64)
DYNAMICS = (60, 100, 140)
PRIMARY = 48000
ROOM = 100
COUNT = 127 * 88
# The full 8 x 3 x 3 primary matrix is measured even for arms expected
# to have identical unshifted responses.
EXTRA_NAMES = ("control", "work", "graded", "shift", "graded-c")


def schedule(tag):
    if tag == "primary":
        return list(product((PRIMARY,), SOFT, DYNAMICS, models.MODELS))
    if tag == "rates":
        return list(product((44100, 88200, 96000), (0, 127), (100,), EXTRA_NAMES))
    raise ValueError(tag)


def verify(rows, code, setting):
    if code not in (0, 1) or not rows:
        raise ValueError("Failed to execute dynamics")
    summary = rows[-1]
    hz, soft, dynamics, _ = setting
    if (
        summary["rate"],
        summary["soft"],
        summary["dynamics"],
        summary["room"],
        summary["strikes"],
        summary["pass"],
    ) != (hz, soft, dynamics, ROOM, COUNT, code == 0):
        raise ValueError("Unmatched test, pass status or strike count")
    actual = {"inversion": [], "jump": []}
    for item in rows[:-1]:
        (group,) = [g for g in actual if g in item]
        point = item[group]
        if (
            item["rate"] != hz
            or not 21 <= point["key"] <= 108
            or not 1 <= point["velocity"] <= 127
            or not math.isfinite(point["db"])
        ):
            raise ValueError("Out of range exception")
        if (
            group == "inversion"
            and (point["velocity"] == 1 or point["db"] >= 0)
            or group == "jump"
            and (point["key"] == 21 or abs(point["db"]) < 6)
        ):
            raise ValueError("Invalid exception type")
        actual[group].append((point["key"], point["velocity"]))
    for group, field in (("inversion", "inversions"), ("jump", "jumps_above_6_db")):
        marks = actual[group]
        if len(set(marks)) != len(marks) or len(marks) != summary[field]:
            raise ValueError("Unreported or duplicate failures")
    # The native pass bit uses the complete precision. The counters are
    # exact; the displayed decibels are only decimal approximations.
    if summary["pass"] and (rows[:-1] or summary["attack_0_20_ms"]["inversions"]):
        raise ValueError("Unexpected pass")
    return summary


def paths(folder, names):
    suffix = "Release/atelier_core.lib" if WIN else "libatelier_core.a"
    return {k: folder / k / "build" / suffix for k in names}


def metadata(folder, target, tag):
    names = sorted({name for *_, name in schedule(tag)})
    lib = paths(folder, names)
    stamp = models.identities(folder, names)[1]
    for k, p in lib.items():
        stamp[k]["static"] = ledger.digest(p)
    data = target / "dynamics.cpp"
    if variant.git("show", models.SOURCE + ":tests/dynamics.cpp") != data.read_bytes():
        raise ValueError("The dynamics test source must remain unchanged")
    # The instrumented entry below receives the fractional command after
    # these three exact expressions. It never replaces the full signal test.
    source = (folder / "control/source/engine/piano.cpp").read_text(encoding="utf8")
    if not all(
        x in source
        for x in (
            "float u = unit(value / 127.f);",
            "float x = (velocity - 64) / 63.f;",
            "velocity += (m->params.dynamics - 1) * (velocity - 64) * (1 - x * x);",
        )
    ):
        raise ValueError("Unexpected pedal or key mapping")
    return {
        "tag": tag,
        "study": "R40c",
        "instruments": stamp,
        "test": ledger.digest(data),
        "initial": ledger.digest(HERE / "initial.cpp") if tag == "primary" else None,
        "driver": ledger.digest(__file__),
        "cmake": ledger.digest(HERE / "CMakeLists.txt"),
    }


def binary(target, name, program="dynamics"):
    stem = program + "_" + name
    return target / "build" / (("Release/" + stem + ".exe") if WIN else stem)


def launch(target, names):
    registry = {}
    for name in names:
        exe = binary(target, name, "initial")
        identity = ledger.build_identity(exe)
        csv = target / (name + ".csv")
        with csv.open("xb") as stream:
            output = subprocess.run(
                [exe.resolve()], cwd=target, check=True, stdout=stream, stderr=subprocess.PIPE
            )
        results = [json.loads(t) for t in output.stderr.splitlines()]
        if [r["soft"] for r in results] != [0, 64, 127] or any(
            r["count"] != 88 * 81 * 126 or r["rigid"] != 152025 for r in results
        ):
            raise ValueError("Incomplete speed checks")
        registry[name] = {"initial": identity, "table": ledger.digest(csv), "checks": results}
    return registry


def run(folder, target, tag, jobs):
    target.mkdir(parents=True)
    start = time.monotonic()
    test = target / "dynamics.cpp"
    test.write_bytes(variant.git("show", models.SOURCE + ":tests/dynamics.cpp"))
    identity = metadata(folder, target, tag)
    names = list(identity["instruments"])
    build = [
        "cmake",
        "-S",
        str(HERE),
        "-B",
        "build",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCAPTURE_LAUNCH=" + ("ON" if tag == "primary" else "OFF"),
        "-DENGINES=" + str(folder.resolve()),
        "-DINPUT_TEST=" + str(test.resolve()),
        "-DMODELS=" + ";".join(names),
    ]
    if WIN:
        build += ["-A", "x64"]
    commands = [build, ["cmake", "--build", "build", "--config", "Release", "--parallel", str(jobs)]]
    ledger.write_new(
        target / "start.json",
        {
            "identity": identity,
            "schedule": schedule(tag),
            "commands": commands,
            "environment": ledger.environment(),
            "started": ledger.timestamp(),
        },
    )
    with (target / "build.log").open("xb") as out:
        for cmd in commands:
            subprocess.run(cmd, check=True, cwd=target, stdout=out, stderr=subprocess.STDOUT)
    programs = {k: ledger.build_identity(binary(target, k)) for k in names}
    if tag == "primary":
        for k, result in launch(target, names).items():
            programs[k]["launch"] = result
    ledger.write_new(target / "binaries.json", programs)
    log = target / "cases.jsonl"
    with log.open("x", encoding="utf8", newline="\n") as stream:
        for setting in schedule(tag):
            hz, soft, d, name = setting
            exe = binary(target, name)
            if ledger.digest(exe) != programs[name]["sha256"]:
                raise ValueError("Binary changed")
            when = time.monotonic()
            proc = subprocess.run(
                [exe.resolve(), str(hz), str(soft), str(d), str(ROOM)],
                cwd=target,
                capture_output=True,
                check=False,
            )
            if proc.stderr:
                raise RuntimeError(proc.stderr)
            rows = [json.loads(t) for t in proc.stdout.splitlines()]
            item = {
                "setting": setting,
                "rows": rows,
                "returncode": proc.returncode,
                "seconds": time.monotonic() - when,
            }
            print(json.dumps(item, allow_nan=False), file=stream, flush=True)
            result = verify(rows, proc.returncode, setting)
            print(*setting, result["pass"], result["inversions"], result["min_velocity_step"]["db"], flush=True)
    if metadata(folder, target, tag) != identity:
        raise ValueError("Sources changed")
    ledger.write_new(
        target / "finish.json",
        {
            "seconds": time.monotonic() - start,
            "files": {p: ledger.digest(target / p) for p in ("start.json", "binaries.json", log.name)},
        },
    )


def replay(folder, target, tag):
    files = ["start.json", "binaries.json", "cases.jsonl"]
    end = json.loads((target / "finish.json").read_bytes())
    if end["files"] != {p: ledger.digest(target / p) for p in files}:
        raise ValueError("Different recordings")
    plan = json.loads((target / "start.json").read_bytes())
    if plan["identity"] != metadata(folder, target, tag) or plan["schedule"] != list(map(list, schedule(tag))):
        raise ValueError("Changed design")
    compiled = json.loads((target / "binaries.json").read_bytes())
    for name in plan["identity"]["instruments"]:
        if compiled[name]["sha256"] != ledger.digest(binary(target, name)):
            raise ValueError("Changed compiled test")
        if tag == "primary":
            probe = compiled[name]["launch"]
            if probe["initial"]["sha256"] != ledger.digest(binary(target, name, "initial")) or probe[
                "table"
            ] != ledger.digest(target / (name + ".csv")):
                raise ValueError("Changed initial condition checks")
    result = {}
    with (target / "cases.jsonl").open(encoding="utf8") as fp:
        for line, setting in zip(fp, schedule(tag), strict=True):
            r = json.loads(line)
            if tuple(r["setting"]) != setting:
                raise ValueError("Different case")
            verify(r["rows"], r["returncode"], setting)
            result[setting] = r["rows"]
    return result, {"plan": plan, "binaries": compiled, "end": end}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("tag", choices=("primary", "rates"))
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    a = parser.parse_args()
    run(a.folder, a.target, a.tag, a.jobs)
    data, evidence = replay(a.folder, a.target, a.tag)
    print(
        len(data), "completed", len(data) * COUNT, "strikes", sum(v[-1]["pass"] for v in data.values()), "pass"
    )
