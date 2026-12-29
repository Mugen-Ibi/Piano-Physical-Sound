"""A10i event/state checks through production and same-binary research instances."""

import argparse
import ctypes as ct
import json
import struct
from contextlib import ExitStack
from hashlib import sha256
from itertools import product
from pathlib import Path

from research.benchmarks.host import signals
from research.experiments import partition, prefix
from research.framework import native
from research.framework.native import Engine, Event, Library

from .. import prelude
from . import models
from .models import ledger, require

ORDERS = ((0, 1, 1, 0), (1, 0, 0, 1))
HOST = 4


def toggle(engine, value=-1):
    fn = engine.lib._lib.atelier_test_prelude
    fn.argtypes, fn.restype = [ct.c_void_p, ct.c_int32], ct.c_int32
    return fn(engine._owned(), value)


def transitions(e, status):
    def expect(fresh):
        require(toggle(e) == int(fresh and status), "Incorrect entry state")

    expect(True)
    require(toggle(e, 5) == -1, "Invalid control accepted")
    expect(True)
    try:
        e.render(1, [Event.on(0, 60, 127), Event.on(0, 20, 30)])
    except ValueError:
        pass
    else:
        raise ValueError("Invalid key accepted")
    require(e.state()["events"] == 0, "Partially consumed invalid buffer")
    expect(True)
    e.render(5, [Event.on(0, 60, 0), Event.off(0, 108), Event.cc(2, 121, 0), Event.cc(3, 123, 0)])
    expect(True)
    e.render(1, [Event.on(0, 21, 1), Event.off(0, 21), Event.cc(0, 123, 0)])
    expect(False)
    e.render(1, [Event.cc(0, 120, 0), Event.on(0, 60, 86)])
    expect(False)
    fn = e.lib._lib.atelier_test_stop
    fn.argtypes, fn.restype = [ct.c_void_p], None
    fn(e._owned())
    e.render(97, [Event.cc(0, 121, 0)])
    expect(False)
    e.render(2, [Event.on(0, 40, 60), Event.cc(1, 120, 0)])
    expect(True)
    rate = e.state()["sample_rate"]
    for r in (rate, 48000 if rate != 48000 else 96000, rate):
        e.render(1, [Event.on(0, 89, 127)])
        expect(False)
        e.set_sample_rate(r)
        expect(True)
    e.render(1, [Event.on(0, 74, 111)])
    e.reset()
    expect(True)


def slots(stack, libs, group, rate, backend, order):
    def instance(name):
        return stack.enter_context(Engine(libs[name], rate, backend))

    banks = [instance(name) for name in group[:2]]
    if len(group) > 2:
        lab = [instance(group[2]) for _ in order]
        for engine, flag in zip(lab, order, strict=True):
            require(toggle(engine, flag) == flag, "Enable or disable failed")
        for engine, flag in zip(lab, order, strict=True):
            transitions(engine, flag)
        require([toggle(e) for e in lab] == list(order), "Cross-instance setting leak")
        banks.extend(lab)
    return banks


def describe(result):
    signal, state, parameters = result

    def encode(d):
        return {k: struct.pack("<f", v).hex() if isinstance(v, float) else v for k, v in d.items()}

    return {"sha": sha256(signal).hexdigest(), "state": encode(state), "params": encode(parameters)}


def panels(libs, group, order):
    result = {}
    for rate, backend in product(prelude.RATES, prefix.BACKENDS):
        with ExitStack() as stack:
            instances = slots(stack, libs, group, rate, backend, order)
            for name, (length, _) in prelude.jobs(rate).items():
                for kind, pattern in prelude.PATTERNS.items():
                    if kind == "one" and length > 2049:
                        continue
                    rows = [prelude.run_job(e, rate, name, pattern) for e in instances]
                    if order:
                        expected = [flag if name in ("silence", "pedal") else 0 for flag in order]
                        require([toggle(e) for e in instances[2:]] == expected, "Postcondition changed")
                    desc = [describe(r) for r in rows]
                    delta = {
                        str(i): partition.difference(rows[0][0], r[0])
                        for i, r in enumerate(rows)
                        if desc[i] != desc[0]
                    }
                    result[f"{rate}/{backend}/{name}/{kind}"] = {
                        "n": length,
                        "ref": desc[0],
                        "differences": delta,
                        "observed": {str(i): v for i, v in enumerate(desc) if v != desc[0]},
                    }
    require(len(result) == 264 and sum(r["n"] for r in result.values()) == 1661164, "A10g coverage")
    return result


def stamp(root):
    paths = [
        __file__,
        native.__file__,
        prelude.__file__,
        models.__file__,
        partition.__file__,
        models.PLAN,
        prefix.__file__,
    ]
    return {
        "scripts": {Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in paths},
        "variants": models.instruments(root)[1],
        "host": signals.sources(),
    }


def read(path):
    return json.loads(path.read_bytes())


def record(root):
    target = root / "entry"
    target.mkdir()
    tag = stamp(root)
    binaries, _ = models.instruments(root)
    tool = signals.build(target / "host", root / "engines/base/source/engine/include")
    ledger.write_new(
        target / "start.json",
        {
            "tag": tag,
            "clock": ledger.timestamp(),
            "host": ledger.environment(),
            "probe": ledger.build_identity(tool),
        },
    )
    evidence = {}
    libs = {k: Library(d) for k, d in binaries.items()}
    for family in (*models.FAMILIES, ("off", "zero")):
        for i, order in enumerate(ORDERS if len(family) == 3 else ((),)):
            path = target / f"{family[0]}-{i}.json"
            panel = panels(libs, family, order)
            ledger.write_new(path, {"order": order, "group": family, "jobs": panel})
            evidence[path.name] = ledger.digest(path)
            print(path.stem, sum(bool(r["differences"]) for r in panel.values()), flush=True)
    for name, binary in binaries.items():
        file = target / (name + ".bin")
        with file.open("xb") as f:
            f.write(signals.run(tool, binary, HOST))
        evidence[file.name] = ledger.digest(file)
    require(
        tag == stamp(root) and read(target / "start.json")["probe"] == ledger.build_identity(tool), "Changed"
    )
    ledger.write_new(
        target / "finish.json",
        {"start": ledger.digest(target / "start.json"), "captured": evidence, "ended": ledger.timestamp()},
    )


def report(root):
    dest = root / "entry"
    start, end = [read(dest / f"{s}.json") for s in ("start", "finish")]
    require(
        end["start"] == ledger.digest(dest / "start.json")
        and stamp(root) == start["tag"]
        and start["probe"] == ledger.build_identity(signals.executable(dest / "host")),
        "Different observer",
    )
    used = set()

    def source(name):
        used.add(name)
        p = dest / name
        require(ledger.digest(p) == end["captured"][name], "Changed capture")
        return p

    output = {"id": "A10i", "start": start, "end": end, "panels": {}, "fp": {}, "holds": []}
    for family in (*models.FAMILIES, ("off", "zero")):
        left = family[0]
        for i, order in enumerate(ORDERS if len(family) == 3 else ((),)):
            record = read(source(f"{left}-{i}.json"))
            require(record["group"] == list(family) and record["order"] == list(order), "Wrong instance order")
            rows = record["jobs"]
            require(len(rows) == 264 and sum(r["n"] for r in rows.values()) == 1661164, "Missing cases")
            hashes = {k: v["ref"] for k, v in rows.items()}
            if not i:
                previous = hashes
            require(hashes == previous, "Reference changed in second order")
            different = {k: v for k, v in rows.items() if v["observed"] or v["differences"]}
            key = f"{left}/{i}"
            output["panels"][key] = {
                "cases": len(rows),
                "group": list(family),
                "order": list(order),
                "different": len(different),
                "first": next(([k, v] for k, v in different.items()), None),
            }
            if different:
                output["holds"].append(key)
        base = source(left + ".bin").read_bytes()
        for name in family[1:]:
            data = signals.compare(HOST, base, source(name + ".bin").read_bytes())
            output["fp"][name] = data
            if data["first_difference"]:
                output["holds"].append(name + "/fp")
    require(set(end["captured"]) == used, "Unaccounted evidence")
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("record", "replay", "verify"))
    p.add_argument("root", type=Path)
    a = p.parse_args()
    if a.action == "record":
        record(a.root)
    result = report(a.root)
    summary = a.root / "entry/summary.json"
    if a.action == "verify":
        require(read(summary) == result, "Entry summary differs")
    else:
        ledger.write_new(summary, result)
    print(result["holds"])
