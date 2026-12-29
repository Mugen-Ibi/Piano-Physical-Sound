"""Check the full A03 schedule and reduce retained format-2 data, without rerendering."""
import argparse
import json
import random
import struct
from pathlib import Path

from build import HERE, ROOT, WORK, digest
from cases import Case, cases
from formal import PLAN, REVISIONS
from run import validate
from stats import EMPTY, GROUP, MEMORY, RUN, dist
from verify import verify

PRIMARY = {("moving", 48000, 64, 8), ("chord", 48000, 64, 64),
           ("chord", 48000, 64, 88), ("chord", 96000, 32, 88)}


def decision(pairs):
    return dict(both_lower=sum(t < u and c < v for ((u, v), (t, c)) in pairs),
                both_higher=sum(t > u and c > v for ((u, v), (t, c)) in pairs),
                both_20pct_lower=sum(5*t <= 4*u and 5*c <= 4*v for ((u, v), (t, c)) in pairs))


def primary(row, trace, names):
    case = Case(*row["case"])
    skip = (3 * case.rate + 10 * case.block - 1) // (10 * case.block)
    trace.seek(row["trace_offset"])
    pairs = []
    for order in row["order"]:
        totals = {}
        for name in order:
            trace.seek(skip * 16, 1)
            raw = trace.read((case.blocks - skip) * 16)
            totals[name] = list(map(sum, zip(*struct.iter_unpack("<QQ", raw))))
            trace.seek(EMPTY * 16, 1)
        pairs.append([totals[k] for k in names])
    counts = decision(pairs)
    a, b = (row["results"][k]["groups"]["all"] for k in names)
    j = GROUP.index("p99_us")
    return dict(**counts, warm_tick_cycle_pairs=pairs,
                passed=counts["both_20pct_lower"] >= 16 and b[j] <= a[j] and b[1] <= a[1])


def compact(result):
    trials = [dict(zip(RUN, t, strict=True)) for t in result["trials"]]
    if any(t != [0, 0, 0] for t in result["playback"]):
        raise ValueError("Playback allocation or deletion")
    scale = 1e6 / result["hz"]
    peaks = {k: max(t[k] for t in trials if t[k] is not None)
             for k in RUN if k.startswith("max_") and trials[0][k] is not None}
    return dict(groups=result["groups"], empty=result["empty"],
                empty_pct=result["empty_mean_pct_of_all_us"], loop_cpu_pct=result["loop_cpu_pct"],
                first_us=dist([t["first_ticks"] for t in trials], scale),
                init_us=dist([t["init_ticks"] for t in trials], scale),
                peak_memory=list(map(max, zip(*result["done"]))),
                playback_faults=[b[-1] - a[-1] for a, b in zip(result["ready"], result["done"])],
                load_10s_pct=result.get("load_10s_pct", []), **peaks)


def report(prefix):
    info = validate({name: WORK / name / "bin/Release/capacity.exe" for name in REVISIONS})
    if {n: v["revision"] for n, v in info.items()} != REVISIONS:
        raise ValueError("Wrong revision")
    scripts = {f: digest(HERE / f) for f in ("cases.py", "stats.py", "run.py")}
    fixture = ROOT / "research/measurements/architecture/before-signal.json"
    snapshots = {tuple(r["case"]): r["sha256"] for r in json.loads(fixture.read_bytes())["buffers"]}
    echo = int((WORK / "a08/echo.txt").read_bytes().splitlines()[0])
    hashes, clocks, files = {}, set(), {}
    processes = callbacks = 0
    for suite, repeats, names in PLAN:
        backend = "sse2" if names[0] == "a0s2" else "avx2"
        d = WORK / "-".join((prefix, suite, names[0], names[-1]))
        record = d / "capacity.json"
        doc = json.loads(record.read_bytes())
        log = list(map(json.loads, (d / "progress.jsonl").read_bytes().splitlines()))
        if (doc["version"] != 2 or doc["seed"] != 703 or doc["scripts"] != scripts
                or doc["suite"] != suite or doc["repeats"] != repeats or doc["backend"] != backend
                or doc["builds"] != {n: info[n] for n in names} or doc["control"] != names[0]
                or log != doc["profiles"] or doc["groups"] != GROUP or doc["trials"] != RUN):
            raise ValueError(f"Run mismatch: {d}")
        verify(d)
        rng = random.Random(703)
        workload = list(cases(suite, echo))
        rng.shuffle(workload)
        batch = {k: doc[k] for k in ("started", "finished", "elapsed_s", "trace_sha256", "system",
                                     "python", "processor", "backend", "suite", "repeats")}
        files[d.name] = batch
        batch.update(record_sha256=digest(record), builds=names, rows=[])
        with (d / "samples.bin").open("rb") as trace:
            for case, row in zip(workload, log, strict=True):
                if (list(case) != row["case"] or row["bytes"] != case.frames * 8
                        or set(row["results"]) != set(names)):
                    raise ValueError(f"Wrong workload: {case}")
                for i, actual in enumerate(row["order"]):
                    if i % 2 == 0:
                        order = list(names)
                        rng.shuffle(order)
                    else:
                        order.reverse()
                    if actual != order:
                        raise ValueError("Unbalanced order")
                key = (backend, case.mode, case.rate, case.keys, case.frames)
                if hashes.setdefault(key, row["sha256"]) != row["sha256"]:
                    raise ValueError(f"Signal mismatch: {key}")
                if suite == "compat" and backend == "avx2":
                    if doc["snapshot"] != digest(fixture) or snapshots[case[:5]] != row["sha256"]:
                        raise ValueError("Baseline signal mismatch")
                processes += repeats * len(names)
                callbacks += repeats * len(names) * case.blocks
                clocks.update((r["msvc"], r["hz"]) for r in row["results"].values())
                out = {k: row[k] for k in ("case", "input", "sha256", "budget_us")}
                batch["rows"].append(out)
                if suite != "compat":
                    out.update(results={k: compact(row["results"][k]) for k in names},
                               delta_pct=row["delta_pct"][names[1]])
                if suite == "daily" and backend == "avx2" and case[:4] in PRIMARY:
                    out["primary"] = primary(row, trace, names)
        if suite == "daily" and backend == "avx2":
            passed = [r["primary"]["passed"] for r in batch["rows"] if "primary" in r]
            if len(passed) != 4:
                raise ValueError("Primary coverage")
            batch["passed"] = all(passed)
    if len(clocks) != 1:
        raise ValueError("Inconsistent compiler or timer")
    msvc, hz = clocks.pop()
    return dict(builds=info, scripts=scripts, msvc=msvc, hz=hz, processes=processes, callbacks=callbacks,
                empty_calls=processes * EMPTY, case_fields=Case._fields, groups=GROUP,
                empty=GROUP[3:], memory=MEMORY, batches=files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prefix")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = report(args.prefix)
    with args.output.open("x", encoding="utf8", newline="\n") as f:
        json.dump(result, f, allow_nan=False, separators=(",", ":"))
        f.write("\n")
