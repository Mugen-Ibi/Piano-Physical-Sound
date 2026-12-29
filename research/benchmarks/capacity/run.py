"""Compare isolated Release builds, strictly within one SIMD width. No audio device."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import platform
import random
import struct
import subprocess
import time

from build import HERE, ROOT, WORK, PROBE, create, digest
from cases import Case, SUITES, cases, events
from stats import EMPTY, GROUP, RUN, HEAP, MEMORY, paired, summarize


def encode(case, stream):
    fields = (case.rate, case.block, case.blocks, case.kib, len(stream))
    return (" ".join(map(str, fields)) + "\n" +
            "".join("%d %d %d %d\n" % e for e in stream)).encode("ascii")


def execute(exe, backend, case, data, trace):
    result = subprocess.check_output([exe, backend], input=data)
    offset = result.index(b"\n") + 1
    meta = json.loads(result[:offset])
    split = offset + 16 * (case.blocks + EMPTY)
    samples, signal = memoryview(result)[offset:split], memoryview(result)[split:]
    if meta["backend"] != backend or len(signal) != case.frames * 8:
        raise ValueError("Unexpected backend or frame count")
    if meta["playback"] != [0, 0, 0] or (meta["peak"] == 0) != (case.keys == 0):
        raise ValueError(f"Realtime allocation, free or signal level error: {meta}")
    if case.keys == 0 and any(signal):
        raise ValueError("Nonzero bytes in silent control")
    trace.write(samples)
    meta["empty"] = list(struct.iter_unpack("<QQ", samples[-16 * EMPTY:]))
    return meta, list(struct.iter_unpack("<QQ", samples[:-16 * EMPTY])), signal


def measure(case, builds, echo, repeats, backend, rng, trace):
    stream = list(events(case, echo))
    data = encode(case, stream)
    runs = {k: [] for k in builds}
    orders = []
    reference = None
    start = trace.tell()
    for i in range(repeats):
        if i % 2 == 0:
            order = list(builds)
            rng.shuffle(order)
        else:
            order.reverse()
        orders.append(order.copy())
        for name in order:
            meta, samples, signal = execute(builds[name], backend, case, data, trace)
            if reference is None:
                reference = signal
                peak = meta["peak"]
            elif reference != signal:
                j = next(j for j, (x, y) in enumerate(zip(reference, signal)) if x != y)
                raise ValueError(f"{name} {case} repeat {i} differs at byte {j}")
            runs[name].append((meta, samples))
            del signal
    summary = {k: summarize(case, stream, v) for k, v in runs.items()}
    if len({(v["hz"], v["msvc"]) for v in summary.values()}) != 1:
        raise ValueError("Compiler or timer mismatch")
    control = next(iter(summary))
    changes = {k: paired(summary[control], v) for k, v in summary.items() if k != control}
    return dict(case=case, events=len(stream), input=hashlib.sha256(data).hexdigest(),
                bytes=len(reference), peak=peak, sha256=hashlib.sha256(reference).hexdigest(),
                budget_us=round(case.block * 1e6 / case.rate, 6), order=orders, trace_offset=start,
                results=summary, delta_pct=changes)


def validate(builds):
    info = {}
    for name, exe in builds.items():
        folder = WORK / name
        meta = json.loads((folder / "build.json").read_bytes())
        if (digest(exe) != meta["executable"] or digest(folder / "echo.txt") != meta["events"]
                or meta["probe"] != {file: digest(HERE / file) for file in PROBE}):
            raise ValueError(f"Different executable, event file or probe: {name}")
        info[name] = meta
    if len({(v["score"], v["events"]) for v in info.values()}) != 1:
        raise ValueError("Example content or parser output changed")
    return info


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def run(args):
    builds = {name: WORK / name / "bin/Release/capacity.exe" for name in args.builds}
    info = validate(builds)
    dest = create(args.output)
    lines = (WORK / args.builds[0] / "echo.txt").read_bytes().splitlines()
    echo = [tuple(map(int, s.split())) for s in lines[1:]]
    workload = list(cases(args.suite, int(lines[0])))
    rng = random.Random(args.seed)
    rng.shuffle(workload)
    result = dict(version=2, suite=args.suite, seed=args.seed, repeats=args.repeats, backend=args.backend,
                  builds=info, control=args.builds[0], started=now(), python=platform.python_version(),
                  system=platform.platform(), processor=os.environ.get("PROCESSOR_IDENTIFIER"),
                  scripts={f: digest(HERE / f) for f in ("cases.py", "stats.py", "run.py")},
                  case_fields=Case._fields, groups=GROUP, trials=RUN, heap=HEAP, memory=MEMORY,
                  empty_calls_per_trial=EMPTY, empty=GROUP[3:], profiles=[])
    snapshot = {}
    if args.suite == "compat" and args.backend == "avx2":
        fixture = ROOT / "research/measurements/architecture/before-signal.json"
        result["snapshot"] = digest(fixture)
        snapshot = {tuple(row["case"]): row["sha256"] for row in json.loads(fixture.read_bytes())["buffers"]
                    if row["case"][0] in ("chord", "moving", "wet")}
        if set(snapshot) != {case[:5] for case in workload}:
            raise ValueError("Snapshot coverage changed")
    start = time.monotonic()
    hashes = {}
    with (dest / "samples.bin").open("xb") as trace, (dest / "progress.jsonl").open("x", encoding="utf8") as log:
        for i, case in enumerate(workload):
            row = measure(case, builds, echo, args.repeats, args.backend, rng, trace)
            key = (case.mode, case.rate, case.keys, case.frames)
            if hashes.setdefault(key, row["sha256"]) != row["sha256"]:
                raise ValueError(f"Block or interference mismatch: {case}")
            if snapshot and snapshot[case[:5]] != row["sha256"]:
                raise ValueError(f"Snapshot mismatch: {case}")
            result["profiles"].append(row)
            print(json.dumps(row, allow_nan=False), file=log, flush=True)
            print(i + 1, "/", len(workload), f"{time.monotonic() - start:.1f}s", *case, flush=True)
    result.update(finished=now(), elapsed_s=round(time.monotonic() - start, 3),
                  trace_sha256=digest(dest / "samples.bin"))
    with (dest / "capacity.json").open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=SUITES)
    parser.add_argument("output", help="New folder under artifacts/architecture/capacity")
    parser.add_argument("builds", nargs="+", help="Control first, followed by other builds")
    parser.add_argument("--backend", choices=("avx2", "sse2"), default="avx2")
    parser.add_argument("--seed", type=int, default=703)
    parser.add_argument("--repeats", type=int, default=2)
    opts = parser.parse_args()
    if any(not all(c.isalnum() or c in "-_" for c in name) for name in opts.builds):
        parser.error("Build names must be local directory names")
    if len(set(opts.builds)) != len(opts.builds) or opts.repeats < 1:
        parser.error("Use distinct build names and positive repeats")
    run(opts)
