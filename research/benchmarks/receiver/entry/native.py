"""Run in a fresh stage with the pinned A10h event encoder and A10 timing DLL."""

import argparse
import ctypes as ct
import datetime
import hashlib
import json
import random
from pathlib import Path

import a10
import numpy as np

VARS = ("P", "E", "D0", "T0", "T1", "D1")
SEED = 10107
ADDED = ("entry0", "entryL", "many0", "many17", "manyL", "warm0", "warm17", "warmL")
EXPANDED = ("entry", *ADDED)
SMOKE = ("repeat", "fall", "charged", "sweep", *EXPANDED)
OFFSETS = (0, 1, 5, 2, 4, 3)


def check(condition):
    if not condition:
        raise ValueError("A10j input, configuration or measured data mismatch")


def new(path, payload):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(payload, f, sort_keys=True, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def schedules():
    rows = a10.checked()
    tests = [g for g in rows if g["case"] == "entry"]
    for g in tests:
        for name in ADDED:
            offset = g["n"] - 1 if name.endswith("L") else 17 if name.endswith("17") else 0
            keys = [60] if name.startswith("entry") else list(range(21, 109))
            events = [(128 * g["n"] + offset, 1, k, 100) for k in keys]
            before = list(g["before"])
            if name.startswith("warm"):
                before.extend((0, 1, k, 100) for k in keys)
            rows.append(
                g | {"case": name, "id": g["id"].removesuffix("entry") + name, "before": before, "ev": events}
            )
    for g in rows:
        ev, pos = a10.encode(g)
        check(
            [
                (i * g["n"] + ev[j].offset, ev[j].type, ev[j].key, int(ev[j].value))
                for i in range(g["calls"])
                for j in range(pos[i], pos[i + 1])
            ]
            == g["ev"]
        )
    return rows


def allocation(i):
    # Two independent factors over the uniformly shuffled inputs.
    return list(reversed(VARS)) if (i // 2) % 2 else list(VARS)


def order(i, rep):
    return [VARS[(i + rep + j) % 6] for j in OFFSETS]


def groups(mode, rows):
    if mode == "preflight":
        return [g for g in rows if g["case"] in SMOKE and (g["hz"], g["n"], g["phase"]) == (48000, 127, 3)]
    shuffled = list(rows)
    random.Random(SEED).shuffle(shuffled)
    return shuffled


def instances(parent, g, index):
    result = {}
    for tag in allocation(index):
        name = tag if tag in ("P", "E") else "lab"
        e = a10.Engine(parent + "_" + name, g["hz"], g["width"])
        if name == "lab":
            toggle = e.dll.atelier_test_prelude
            toggle.argtypes, toggle.restype = [ct.c_void_p, ct.c_int32], ct.c_int32
            status = int(tag.startswith("T"))
            check(toggle(e.h, status) == status)
        result[tag] = e
    check(len({result[t].h.value for t in VARS}) == len(VARS))
    check(len({result[t].dll._handle for t in VARS[2:]}) == 1)
    for tag, e in result.items():
        if tag not in ("P", "E"):
            check(e.dll.atelier_test_prelude(e.h, -1) == int(tag.startswith("T")))
        e.play((8192, [(0, 1, 60, 80)], {}), [8192])
    return result


def execute(fn, engine, g, cpu, empty=False):
    engine.play((g["warm"], g["before"], {}), [g["warm"]])
    n, calls = g["n"], g["calls"]
    buf = np.full(2 * calls * n, np.nan, dtype="f")
    ev, offsets = a10.encode(g)
    times = (a10.Sample * calls)()
    a10.ok(fn(engine.dll.atelier_process, engine.h, buf.ctypes.data, n, ev, offsets, calls, times, cpu, empty))
    check(empty or (np.isfinite(buf).all() and abs(buf).max() <= 1))
    check(
        all(
            t.events == offsets[i + 1] - offsets[i] and t.cpu == cpu and t.cycles > 0 and (empty or t.ticks > 0)
            for i, t in enumerate(times)
        )
    )
    return buf, bytes(times)


def timestamp():
    return datetime.datetime.now(datetime.UTC).isoformat()


def trial(fn, g, parent, i, cpu, smoke, metadata, raw):
    engines = instances(parent, g, i)
    expected = None
    for rep in range(1 if smoke else 6):
        for tag in order(i, rep):
            e = engines[tag]
            buf, data = execute(fn, e, g, cpu)
            value = a10.sha(buf)
            if expected is None:
                expected = value
            record = {
                "case": g["id"],
                "parent": parent,
                "rep": rep,
                "v": tag,
                "sha": value,
                "position": raw.tell(),
                "ticks_hash": hashlib.sha256(data).hexdigest(),
            }
            raw.write(data)
            print(json.dumps(record, separators=(",", ":")), file=metadata)
            check(expected == value)
            if smoke:
                more = [(g["warm"] + t, *q) for t, *q in g["ev"]]
                schedule = (g["warm"] + g["calls"] * g["n"], g["before"] + more, {})
                ref = e.play(schedule, [g["warm"]] + [g["n"]] * g["calls"])
                check(a10.sha(ref[g["warm"] * 2 :]) == value)


def measure(mode, cpu):
    check(__debug__ and cpu == 2 and ct.sizeof(a10.Sample) == 24)
    target = Path(mode)
    target.mkdir()
    inputs = json.loads(Path("inputs.json").read_bytes())
    rows = groups(mode, inputs)
    check(len(rows) == (26 if mode == "preflight" else 336))
    check(json.loads(json.dumps(schedules())) == inputs)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentThread.restype = ct.c_void_p
    kernel.SetThreadAffinityMask.argtypes = [ct.c_void_p, ct.c_size_t]
    kernel.SetThreadAffinityMask.restype = ct.c_size_t
    thread = kernel.GetCurrentThread()
    freq = ct.c_longlong()
    check(kernel.QueryPerformanceFrequency(ct.byref(freq)) and freq.value > 0)
    timer = ct.CDLL(str(a10.NATIVE))
    timer.run.argtypes = [a10.V, a10.V, a10.V, a10.U, a10.V, a10.V, a10.U, a10.V, a10.U, ct.c_bool]
    new(
        target / "start.json",
        {
            "mode": mode,
            "start": timestamp(),
            "qpc": freq.value,
            "cpu": cpu,
            "lock": a10.sha(Path("lock.json").read_bytes()),
        },
    )
    prior = kernel.SetThreadAffinityMask(thread, 1 << cpu)
    if not prior:
        raise OSError(ct.get_last_error(), "CPU unavailable")
    try:
        blank = a10.setup(48000, 1, 127, 0, "idle")
        blank["calls"] = 4096
        _, overhead = execute(timer.run, a10.Engine("base_P", 48000, 1), blank, cpu, True)
        with (target / "empty.bin").open("xb") as f:
            f.write(overhead)
        with (
            (target / "runs.jsonl").open("x", encoding="utf8", newline="\n") as meta,
            (target / "calls.bin").open("xb") as raw,
        ):
            for i, g in enumerate(rows):
                for parent in ("base", "direct36") if i % 2 == 0 else ("direct36", "base"):
                    trial(timer.run, g, parent, i, cpu, mode == "preflight", meta, raw)
                meta.flush()
                raw.flush()
                if (i + 1) % 8 == 0 or i + 1 == len(rows):
                    print(timestamp(), mode, i + 1, len(rows), flush=True)
    finally:
        check(kernel.SetThreadAffinityMask(thread, prior))
    new(
        target / "done.json",
        {
            "end": timestamp(),
            "groups": len(rows),
            "inputs": a10.sha(Path("inputs.json").read_bytes()),
            "lock": a10.sha(Path("lock.json").read_bytes()),
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("inputs", "preflight", "formal"))
    args = p.parse_args()
    if args.mode == "inputs":
        new(Path("inputs.json"), schedules())
    else:
        measure(args.mode, 2)
