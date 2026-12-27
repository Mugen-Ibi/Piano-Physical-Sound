"""Run one release dynamics grid for a named collection of archived engines.

The fixed R40c CMake probes and the product's pass bit remain the definitions
of the measurement. The grid, source tree, and allowed instruments are inputs,
so studies can share the runner without editing earlier protocols.
"""

import json
import subprocess
import time
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from .law import steps


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def identity(folder, target, spec):
    # A study module supplies ID, PLAN, SOURCE, NAMES, instruments().
    names = spec.NAMES
    instruments = spec.instruments(folder)[1]
    require(tuple(instruments) == tuple(names) and len(set(names)) == len(names), "Instrument order changed")
    for k, path in steps.paths(folder, names).items():
        instruments[k]["static"] = ledger.digest(path)
    test = target / "dynamics.cpp"
    require(
        variant.git("show", spec.SOURCE + ":tests/dynamics.cpp") == test.read_bytes(),
        "Test source no longer matches archived engine",
    )
    # Keep the mapping copied in the fractional launch observer compatible
    # with the one used by the unmodified product API in *every* arm.
    expected = (
        "float u = unit(value / 127.f);",
        "float x = (velocity - 64) / 63.f;",
        "velocity += (m->params.dynamics - 1) * (velocity - 64) * (1 - x * x);",
    )
    for name in names:
        src = (folder / name / "source/engine/piano.cpp").read_text(encoding="utf8")
        require(all(x in src for x in expected), "Observer requires the original dynamics mapping")
    return {
        "id": spec.ID,
        "source": spec.SOURCE,
        "protocol": ledger.digest(spec.PLAN),
        "instruments": instruments,
        "files": {
            Path(p).name: ledger.digest(p)
            for p in (
                test,
                steps.HERE / "initial.cpp",
                steps.HERE / "CMakeLists.txt",
                __file__,
                steps.__file__,
                spec.__file__,
            )
        },
    }


def commands(folder, target, names, jobs):
    configure = [
        "cmake",
        "-S",
        str(steps.HERE),
        "-B",
        "build",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DCAPTURE_LAUNCH=ON",
        "-DENGINES=" + str(folder.resolve()),
        "-DINPUT_TEST=" + str((target / "dynamics.cpp").resolve()),
        "-DMODELS=" + ";".join(names),
    ]
    if steps.WIN:
        configure += ["-A", "x64"]
    return [configure, ["cmake", "--build", "build", "--config", "Release", "--parallel", str(jobs)]]


def probes(target, names):
    out = {}
    for k, table in steps.launch(target, names).items():
        out[k] = {"test": ledger.build_identity(steps.binary(target, k)), "launch": table}
    return out


def observe(target, setting, binaries):
    hz, soft, width, name = setting
    exe = steps.binary(target, name)
    require(ledger.digest(exe) == binaries[name]["test"]["sha256"], "Changed test binary")
    when = time.monotonic()
    proc = subprocess.run(
        [exe.resolve(), str(hz), str(soft), str(width), str(steps.ROOM)],
        cwd=target,
        capture_output=True,
        check=False,
    )
    elapsed = time.monotonic() - when
    if proc.stderr:
        raise RuntimeError(proc.stderr)
    rows = [json.loads(t) for t in proc.stdout.splitlines()]
    steps.verify(rows, proc.returncode, setting)
    return {"setting": setting, "rows": rows, "returncode": proc.returncode, "seconds": elapsed}


def run(folder, target, spec, schedule, jobs):
    require(
        set(spec.NAMES) == {s[-1] for s in schedule} and len(set(schedule)) == len(schedule),
        "Incomplete schedule",
    )
    target.mkdir(parents=True)
    start = time.monotonic()
    with (target / "dynamics.cpp").open("xb") as fp:
        fp.write(variant.git("show", spec.SOURCE + ":tests/dynamics.cpp"))
    stamp = identity(folder, target, spec)
    recipe = commands(folder, target, spec.NAMES, jobs)
    ledger.write_new(
        target / "start.json",
        {
            "identity": stamp,
            "schedule": schedule,
            "commands": recipe,
            "environment": ledger.environment(),
            "started": ledger.timestamp(),
        },
    )
    with (target / "build.log").open("xb") as out:
        for cmd in recipe:
            subprocess.run(cmd, cwd=target, check=True, stdout=out, stderr=subprocess.STDOUT)
    programs = probes(target, spec.NAMES)
    ledger.write_new(target / "binaries.json", programs)
    with (target / "cases.jsonl").open("x", encoding="utf8", newline="\n") as stream:
        for i, setting in enumerate(schedule):
            result = observe(target, setting, programs)
            print(json.dumps(result, allow_nan=False, separators=(",", ":")), file=stream, flush=True)
            last = result["rows"][-1]
            print(
                i + 1, *setting, last["pass"], last["inversions"], last["min_velocity_step"]["db"], flush=True
            )
    require(identity(folder, target, spec) == stamp, "Source changed during test")
    ledger.write_new(
        target / "finish.json",
        {
            "seconds": time.monotonic() - start,
            "ended": ledger.timestamp(),
            "files": capture(target),
        },
    )


def capture(target):
    return {
        name: ledger.digest(target / name)
        for name in ("start.json", "binaries.json", "cases.jsonl", "build.log")
    }


def checks(target, names):
    programs = read(target / "binaries.json")
    require(set(programs) == set(names), "Missing probes")
    for name, program in programs.items():
        table = program["launch"]
        require(
            program["test"] == ledger.build_identity(steps.binary(target, name))
            and table["initial"] == ledger.build_identity(steps.binary(target, name, "initial"))
            and table["table"] == ledger.digest(target / (name + ".csv")),
            "Probe identity mismatch",
        )
        recorded = table["checks"]
        require(
            [r["soft"] for r in recorded] == [0, 64, 127]
            and all(r["count"] == 88 * 81 * 126 and r["rigid"] == 152025 for r in recorded),
            "Incomplete speed scan",
        )
    return programs


def replay(folder, target, spec, schedule):
    end = read(target / "finish.json")
    require(end["files"] == capture(target), "Changed grid measurements")
    first = read(target / "start.json")
    require(
        first["identity"] == identity(folder, target, spec) and first["schedule"] == list(map(list, schedule)),
        "Grid does not match its design",
    )
    programs = checks(target, spec.NAMES)
    results = {}
    with (target / "cases.jsonl").open(encoding="utf8") as fp:
        for line, setting in zip(fp, schedule, strict=True):
            row = json.loads(line)
            require(
                tuple(row["setting"]) == setting and setting not in results and row["seconds"] > 0,
                "Changed case, repeated case or invalid time",
            )
            steps.verify(row["rows"], row["returncode"], setting)
            results[setting] = row["rows"]
    return results, {
        "identity": first["identity"],
        "environment": first["environment"],
        "started": first["started"],
        "probes": programs,
        "end": end,
    }
