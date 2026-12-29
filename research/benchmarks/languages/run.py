"""Check all candidate output, then run the counterbalanced A02 experiment."""
import argparse
import ctypes
import datetime
import hashlib
import json
import random
import re
import struct
import subprocess
import time
import winreg

from build import sha, sources
from plan import BASE, CASES, CPU, GATE, GROUPS, REPS, SEED

HEADER = ("frequency", "loop_ticks", "cycles", "cpu_100ns", "new", "initial_ws", "final_ws",
          "peak_ws", "private", "qpc_pair_ticks", "mxcsr", "floats", "qpc_total_ticks", "qpc_p99_ticks")
PACK = struct.Struct("<14Q")


def clock():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def host():
    k = ctypes.windll.kernel32
    size = ctypes.c_ulong(0)
    k.GetLogicalProcessorInformation(None, ctypes.byref(size))
    data = ctypes.create_string_buffer(size.value)
    if not k.GetLogicalProcessorInformation(data, ctypes.byref(size)):
        raise OSError("GetLogicalProcessorInformation")
    cache = []
    for mask, kind, level, ways, line, capacity, cache_type in struct.iter_unpack("<QI4xBBHII4x", data):
        if mask & (1 << CPU) and kind == 2:
            cache.append(dict(level=level, ways=ways, line=line, capacity=capacity, type=cache_type, mask=mask))
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return dict(cpu=cpu, affinity=CPU, caches=cache)


def schedule():
    # Even-order Williams design. Shuffle labels independently per case
    # and complete cycle. Rotate each row modulo the number of labels.
    rng = random.Random(SEED)
    labels = {}
    for i in range(max(REPS.values())):
        names = list(CASES)
        rng.shuffle(names)
        for name in names:
            mode = CASES[name][0]
            if i >= REPS[mode]:
                continue
            n = len(GROUPS[mode])
            if n % 2 or REPS[mode] % n:
                raise ValueError("Incomplete balanced cycle")
            if i % n == 0:
                labels[name] = rng.sample(GROUPS[mode], n)
            order = [0] + [((j + 1) // 2 if j % 2 else -j // 2) for j in range(1, n)]
            yield i, name, [labels[name][(j + i) % n] for j in order]


def binary(work, label):
    return work / (("A0" if label == "repeat" else label).replace("/", "-") + ".exe")


def execute(work, label, case):
    start = time.perf_counter_ns()
    p = subprocess.run([binary(work, label), *map(str, case), str(CPU)], capture_output=True, check=True)
    wall_ms = (time.perf_counter_ns() - start) / 1e6
    result = dict(zip(HEADER, PACK.unpack_from(p.stdout), strict=True))
    result["process_ms"] = round(wall_ms, 3)
    end = PACK.size + case[-1] * 8
    ticks = p.stdout[PACK.size:end]
    audio = p.stdout[end:]
    mode, _, n, voices, _, blocks = case
    expected = blocks * n * (voices if mode == "h" else 2) + (voices * 16 if mode == "r" else 0)
    if len(audio) != expected * 4 or result["floats"] != expected or result["new"]:
        raise ValueError((case, label, result))
    if result["mxcsr"] & 0xffc0 != 0x1f80:
        raise ValueError("Unexpected FP control flags")
    result["sha256"] = hashlib.sha256(audio).hexdigest()
    if label == "count":
        result["trace"] = json.loads(p.stderr)
    return result, ticks, audio


def compare(actual, expected, name, label):
    if actual != expected:
        pairs = zip(memoryview(expected).cast("I"), memoryview(actual).cast("I"))
        first = next((i, hex(a), hex(b)) for i, (a, b) in enumerate(pairs) if a != b)
        raise ValueError(f"{name} {label} first differing float32 at index, expected, received {first}")


def require_signal(audio, case):
    mode, _, n, voices, _, blocks = case
    data = memoryview(audio).cast("f")
    if mode == "r":
        streams = [data[:n], data[n:2*n], data[-16*voices:]]
    elif mode == "p":
        streams = [data[0::2], data[1::2]]
    else:
        streams = [data]
    if not all(any(stream) for stream in streams):
        raise ValueError(f"Inactive output in {case}")


def validate(work):
    # Preflight data are never pooled with the timed campaign.
    ref = work / "reference"
    ref.mkdir()
    checks = dict(start=clock(), gate=GATE, cases={}, edges={})
    for name, case in CASES.items():
        baseline, _, audio = execute(work, "A0", case)
        require_signal(audio, case)
        (ref / (name + ".f32")).write_bytes(audio)
        labels = [v for v in GROUPS[case[0]] if v not in ("A0", "repeat")]
        for label in [*labels, "count"]:
            data, _, candidate = execute(work, label, case)
            compare(candidate, audio, name, label)
        trace = data["trace"]
        if case[0] != "h" and trace["course_frames"] == 0:
            raise ValueError("receiver was bypassed")
        if case[0] != "r" and trace["nonzero"] == 0:
            raise ValueError("solver was bypassed")
        checks["cases"][name] = dict(sha256=baseline["sha256"], floats=baseline["floats"],
                                      compared=len(labels) + 1, trace=trace)
        print(name, baseline["sha256"], flush=True)
    edge_hash = hashlib.sha256()
    tested = 0
    for n in range(8, 65):
        for count in [1, 2]:
            case = ("r", 48000, n, count, 1, 5)
            _, _, audio = execute(work, "A0", case)
            require_signal(audio, case)
            edge_hash.update(audio)
            for label in GROUPS["r"]:
                if label not in ("A0", "repeat"):
                    _, _, candidate = execute(work, label, case)
                    compare(candidate, audio, case, label)
                    tested += 1
    checks.update(end=clock(), edges=dict(cases=114, comparisons=tested, sha256=edge_hash.hexdigest()))
    (work / "validation.json").write_text(json.dumps(checks, indent=2), encoding="utf-8")


def measure(work, quick):
    validation = json.loads((work / "validation.json").read_text(encoding="utf-8"))
    if validation["gate"] != GATE:
        raise ValueError("Protocol changed since validation")
    # Keep the raw reference streams to compare every timed sample, not just
    # peak levels, and save actual timings without writing during synthesis.
    references = {}
    for name in CASES:
        data = (work / "reference" / (name + ".f32")).read_bytes()
        if hashlib.sha256(data).hexdigest() != validation["cases"][name]["sha256"]:
            raise ValueError("Corrupt reference")
        references[name] = data
    out = work / ("pilot" if quick else "timed")
    out.mkdir()
    meta = dict(start=clock(), host=host(), seed=SEED, sources=sources(), pilot=quick)
    count = 0
    with (out / "runs.ndjson").open("x", encoding="utf-8", newline="\n") as runs, \
            (out / "ticks.bin").open("xb") as ticks:
        for i, name, order in schedule():
            if quick and i:
                break
            for label in order:
                result, samples, audio = execute(work, label, CASES[name])
                compare(audio, references[name], name, label)
                runs.write(json.dumps(dict(case=name, round=i, variant=label, **result)) + "\n")
                ticks.write(samples)
                count += 1
            runs.flush()
            ticks.flush()
            print(clock(), "round", i + 1, name, "runs", count, flush=True)
    meta.update(end=clock(), runs=count, raw_sha256={file: sha(out / file) for file in ["runs.ndjson", "ticks.bin"]})
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("action", choices=["validate", "pilot", "measure"])
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", args.name):
        parser.error("Invalid run name")
    if not ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(-1), ctypes.c_size_t(3 << CPU)):
        raise OSError("Cannot set launcher affinity")
    folder = BASE / args.name
    build = json.loads((folder / "build.json").read_text(encoding="utf-8"))
    current = sources()
    if any(current.get(k) != v for k, v in build["sources"].items()):
        raise ValueError("Source files changed: use a fresh build")
    for variant, item in build["exe"].items():
        if sha(binary(folder, variant)) != item["sha256"]:
            raise ValueError("Modified binary " + variant)
    if args.action == "validate":
        validate(folder)
    else:
        measure(folder, args.action == "pilot")
