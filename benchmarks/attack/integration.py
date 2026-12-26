"""Recompute the R31q A03 batches with their original callbacks. No device IO."""
import argparse
import json
from pathlib import Path
import random
import statistics

import confirm as check
from a11 import (REPEAT, build, cases, header, reduce_row, report, require, save, stats)
from verify import verify

PLAN = (("daily", "avx2", 12, 3129), ("daily", "sse2", 6, 3131),
        ("grid", "avx2", 4, 3133), ("long", "avx2", 4, 3135))


def extra(row):
    ids = [stats.RUN.index(k) for k in ("first_ticks", "misses", "max_consecutive")]
    a, b = ([tuple(t[i] for i in ids) for t in row["results"][n]["trials"]] for n in check.REVISIONS)
    first = [100 * (y[0] / x[0] - 1) for x, y in zip(a, b, strict=True)]
    return dict(first_us_median_pct=round(statistics.median(first), 4),
                misses_by_pair=[[x[1], y[1]] for x, y in zip(a, b, strict=True)],
                longer_streaks=sum(y[2] > x[2] for x, y in zip(a, b, strict=True)))


def extract(folder, builds, suite, backend, repeat, seed, signals, clocks):
    record = folder / "capacity.json"
    raw = json.loads(record.read_bytes())
    log = list(map(json.loads, (folder / "progress.jsonl").read_bytes().splitlines()))
    scripts = {f: build.digest(build.HERE / f) for f in ("cases.py", "stats.py", "run.py")}
    require(raw["version"] == 2 and raw["scripts"] == scripts and raw["builds"] == builds
            and raw["suite"] == suite and raw["repeats"] == repeat and raw["backend"] == backend
            and raw["seed"] == seed and raw["control"] == check.CONTROL and raw["profiles"] == log
            and raw["groups"] == stats.GROUP and raw["trials"] == stats.RUN, "A03 batch changed")
    verify(folder)
    rng = random.Random(seed)
    frames = int((build.WORK / check.CONTROL / "echo.txt").read_bytes().splitlines()[0])
    workload = list(cases.cases(suite, frames))
    rng.shuffle(workload)
    cases_out = []
    with (folder / "samples.bin").open("rb") as trace:
        for case, row in zip(workload, log, strict=True):
            names = list(check.REVISIONS)
            order = []
            for _ in range(repeat // 2):
                pair = names.copy()
                rng.shuffle(pair)
                order.extend((pair, pair[::-1]))
            require(list(case) == row["case"] and order == row["order"], "Unexpected case or order")
            for name in names:
                data = row["results"][name]
                clocks.add((data["hz"], data["msvc"]))
                require(len(clocks) == 1 and len(data["trials"]) == repeat, "Wrong clocks or repetitions")
            key = backend, row["input"]
            require(signals.setdefault(key, row["sha256"]) == row["sha256"], "Signal mismatch")
            result = {k: row[k] for k in ("case", "events", "input", "budget_us", "delta_pct", "sha256")}
            result.update(extra(row))
            result["observations"] = {n: report.compact(row["results"][n]) for n in names}
            if case == REPEAT:
                job = dict(case=list(case), phase=0, names=names, order=order)
                detail = reduce_row(trace, job, row, True)
                result["details"] = detail["details"]
            cases_out.append(result)
    return dict(suite=suite, backend=backend, repeats=repeat, seed=seed, profile=cases_out,
                source=build.digest(record), **{k: raw[k] for k in ("started", "finished", "trace_sha256",
                                                                   "processor", "system", "python")})


def summarize(prefix):
    info = check.binaries()[1]
    signals, clocks = {}, set()
    batches = [extract(build.WORK / f"{prefix}{s}", info, suite, backend, n, s, signals, clocks)
               for suite, backend, n, s in PLAN]
    hz, msvc = clocks.pop()
    return dict(builds=info, scripts={**check.scripts(), Path(__file__).name: build.digest(Path(__file__))},
                hz=hz, msvc=msvc, batches=batches, **header())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--prefix", default="q")
    args = p.parse_args()
    save(args.output, summarize(args.prefix))
