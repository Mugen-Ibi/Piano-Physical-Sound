"""R45d exact single-mode impulse checks, using the headers from the five archived treatments."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from math import atan2, hypot, isfinite, log, log10, pi
from pathlib import Path

from research.framework import provenance as ledger

from ..grid import read, require
from . import models

HERE = Path(__file__).resolve().parent
RATES = (44100, 48000, 88200, 96000)


def frequency_table(source):
    text = (source / "physics/action.h").read_text(encoding="utf8")
    (hz,) = re.findall(r"constexpr float frameHz\[\] = \{([^}]+)\};", text)
    values = [int(v.strip()) for v in hz.split(",")]
    require(
        len(values) == 32 and sorted(set(values)) == values and values[23:25] == [957, 1327],
        "Changed pole bank",
    )
    return values


def evidence(root):
    specs = models.instruments(root / "engines")[1]
    scripts = {p: ledger.digest(HERE / p) for p in ("pole.cpp", "CMakeLists.txt", "poles.py", "pole-plan.md")}
    frequencies = [frequency_table(root / "engines" / name / "source/engine") for name in models.NAMES]
    require(all(x == frequencies[0] for x in frequencies), "Model bank changed")
    return {"id": models.ID, "scripts": scripts, "models": specs, "hz": frequencies[0], "rate": list(RATES)}


def binary(out, name):
    return out / "obj" / ("Release/pole_" + name + ".exe" if sys.platform == "win32" else "pole_" + name)


def file_set(out):
    return {
        name: {"exe": ledger.digest(binary(out, name)), "rows": ledger.digest(out / (name + ".txt"))}
        for name in models.NAMES
    }


def record(root, out, jobs):
    start = time.monotonic()
    refs = evidence(root)
    out.mkdir(parents=True)
    config = [
        "cmake",
        "-S",
        str(HERE),
        "-B",
        "obj",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DTRIAL=" + (root / "engines").as_posix(),
    ]
    if sys.platform == "win32":
        config += ["-A", "x64"]
    commands = [config, ["cmake", "--build", "obj", "--config", "Release", "--parallel", str(jobs)]]
    ledger.write_new(
        out / "start.json",
        {
            "sources": refs,
            "commands": commands,
            "time": ledger.timestamp(),
            "environment": ledger.environment(),
        },
    )
    with (out / "build.log").open("xb") as f:
        for cmd in commands:
            subprocess.run(cmd, cwd=out, check=True, stdout=f, stderr=subprocess.STDOUT)

    def probe(name):
        with (out / (name + ".txt")).open("xb") as f:
            subprocess.run([binary(out, name)], stdout=f, check=True, timeout=120, cwd=out)

    with ThreadPoolExecutor(jobs) as ex:
        list(ex.map(probe, models.NAMES))
    require(refs == evidence(root), "Inputs changed")
    ledger.write_new(
        out / "end.json",
        {
            "source": ledger.digest(out / "start.json"),
            "results": file_set(out),
            "seconds": time.monotonic() - start,
        },
    )


def alpha(name, hz):
    if hz < 1200 or name == "continue":
        return 5.45 + 0.017 * hz
    if name in ("control", "mute"):
        return 2.7 + 0.00035 * hz
    return pi * hz * 0.02


def ratio(x, y):
    return 10 * log10(x / y)


def samples(path, hz):
    lines = []
    for text in path.read_text(encoding="ascii").splitlines():
        r, f, c, s, g, side, total, attack, body = map(float, text.split())
        require(
            all(isfinite(x) for x in (c, s, g, side, total, attack, body))
            and 0 < hypot(c, s) < 1
            and min(g, attack, body) >= 0
            and total >= max(attack, body),
            "Nonfinite or invalid oscillator",
        )
        lines.append((r, f, c, s, g, side, total, attack, body))
    require([(r, f) for r, f, *_ in lines] == [(r, f) for r in RATES for f in hz], "Wrong oscillator list")
    return lines


def verify(root, out):
    data = evidence(root)
    start = read(out / "start.json")
    end = read(out / "end.json")
    require(
        start["sources"] == data
        and end["source"] == ledger.digest(out / "start.json")
        and end["results"] == file_set(out),
        "Changed impulse record",
    )
    groups = {n: samples(out / (n + ".txt"), data["hz"]) for n in models.NAMES}
    high = []
    alarms = []
    e_rate = e_freq = e_level = 0.0
    for i, ref in enumerate(groups["control"]):
        for name, lines in groups.items():
            row = lines[i]
            r, f, c, s, g, side, total, attack, body = row
            require(side == ref[5], "Different spatial weight")
            if f < 1200:
                require(row == ref, "Low resonances should be unchanged")
            if f >= 1200 and name == "mute":
                require(g == total == attack == body == 0 and row[2:4] == ref[2:4], "Nonzero muted impulse")
            if name in ("plate", "continue"):
                require(g == ref[4], "Different pickup")
            if name == "equal":
                require(row[2:4] == groups["plate"][i][2:4], "Different rotation")
            measured = -r * log(hypot(c, s))
            eps_loss = abs(measured - alpha(name, f))
            eps_hz = abs(atan2(s, c) * r / (2 * pi) - f)
            e_rate = max(e_rate, eps_loss)
            e_freq = max(e_freq, eps_hz)
            level = None if total == 0 else ratio(total, ref[6])
            if name == "equal":
                e_level = max(e_level, abs(level))
            if eps_hz > 0.002 or eps_loss > 0.012 or (name == "equal" and abs(level) > 0.02):
                alarms.append([name, r, f, eps_hz, eps_loss, level])
            if f >= 1200:
                high.append(
                    {
                        "name": name,
                        "rate": int(r),
                        "hz": int(f),
                        "alpha": measured,
                        "decay_s": log(1000) / measured,
                        "error_hz": eps_hz,
                        "error_loss": eps_loss,
                        "total_db": level,
                        "gain": g,
                        "energy": total,
                        "attack_db": None if attack == 0 else ratio(attack, ref[7]),
                        "body_db": None if body == 0 else ratio(body, ref[8]),
                        "attack_share": attack / total if total else None,
                        "body_share": body / total if total else None,
                    }
                )
    return {
        "id": models.ID,
        "ending": end,
        "refs": data["scripts"],
        "count": len(groups) * len(groups["control"]),
        "max_error_hz": e_freq,
        "max_error_loss": e_rate,
        "equal_max_abs_db": e_level,
        "flags": alarms,
        "upper": high,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--output", type=Path)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 5))
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    root = args.root.resolve()
    out = (args.output or root / "poles").resolve()
    if not args.verify:
        record(root, out, args.jobs)
    result = verify(root, out)
    dest = out / "summary.json"
    if args.verify:
        require(read(dest) == result, "Different summary")
    else:
        ledger.write_new(dest, result)
    print({k: result[k] for k in ("count", "max_error_hz", "max_error_loss", "equal_max_abs_db", "flags")})
    print(ledger.digest(dest))
