"""R31s. Randomize paired full-engine A03 checks and identical-file controls."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import platform
import random

import confirm as c
from a11 import build, cases, header, now, read_samples, report, require, run, save, sha, stats
from integration import extra

SEED = 3141
N = 20
# Archived 5ef0dfe. Its run writer and fields are identical. The original
# reducer looked for "r31p" even when the right-hand group was named "copy".
FIRST_CAPTURE = "c7bd8e9f59a1f1d78ed5daa3bd551d4bf557aa66c2d3aebf86a4ca12aa77918f"
TESTS = (("sse2", "daily", "chord", 96000, 32, 88),
         ("sse2", "daily", "chord", 48000, 64, 64),
         ("avx2", "grid", "moving", 88200, 128, 8),
         ("avx2", "grid", "moving", 48000, 1024, 8))


def workload():
    for backend, suite, *spec in TESTS:
        case, = (k for k in cases.cases(suite, 0) if list(k[:4]) == spec)
        yield backend, case


def schedule(seed=SEED, n=N):
    require(n > 0 and n % 2 == 0, "Expected an even number of pairs")
    rng = random.Random(seed)
    jobs = [(i, b) for i in range(len(TESTS)) for b in (c.CANDIDATE, c.ALIAS)] * (n // 2)
    rng.shuffle(jobs)
    for i, b in jobs:
        names = [c.CONTROL, b]
        rng.shuffle(names)
        for order in (names, names[::-1]):
            yield dict(condition=i, other=b, order=order)


def inputs():
    return [run.encode(case, list(cases.events(case, []))) for _, case in workload()]


def sources():
    return {**c.scripts(), **{n: build.digest(c.HERE/n) for n in ("integration.py", "guard.py")}}


def record(dest):
    paths, info = c.binaries()
    jobs = list(schedule())
    streams = inputs()
    tests = list(workload())
    dest.mkdir(parents=True)
    plan = dict(seed=SEED, pairs=N, started=now(), builds=info, jobs=jobs, alias={c.ALIAS: c.CONTROL},
                scripts=sources(), input=[sha(data) for data in streams], system=platform.platform(),
                python=platform.python_version())
    save(dest / "plan.json", plan)
    signals, clocks = {}, set()
    with (dest / "samples.bin").open("xb") as trace, (dest / "runs.jsonl").open(
            "x", encoding="utf8", newline="\n") as log:
        for j, job in enumerate(jobs):
            i = job["condition"]
            backend, case = tests[i]
            for n in job["order"]:
                offset = trace.tell()
                meta, data, pcm = run.execute(paths[n], backend, case, streams[i], trace)
                clocks.add((meta["hz"], meta["msvc"]))
                require(len(clocks) == 1 and len(data) == case.blocks and
                        len(meta.pop("empty")) == stats.EMPTY and signals.setdefault(i, pcm) == pcm,
                        "Invalid clock, sample count or audio")
                print(json.dumps(dict(index=j, label=n, meta=meta, offset=offset, pcm=sha(pcm))),
                      file=log, flush=True)
            if (j + 1) % 16 == 0:
                print(now(), j + 1, len(jobs), flush=True)
    require(info == c.binaries()[1] and plan["scripts"] == sources(), "Changed experiment")
    save(dest / "done.json", dict(ended=now(), files=c.checksums(dest)))


def deltas(pairs):
    left, right = zip(*pairs)
    changes = [100 * (y/x - 1) for x, y in zip(left, right, strict=True)]
    v = stats.dist(changes)
    return dict(lower=sum(x < 0 for x in changes), higher=sum(x > 0 for x in changes),
                quartile_pct=[round(stats.rank(sorted(changes), 25), 3), v[1],
                              round(stats.rank(sorted(changes), 75), 3)])


def summary(case, rows, names):
    seq = list(cases.events(case, []))
    groups = {n: stats.summarize(case, seq, rows[n]) for n in names}
    flags = {}
    for k in ("first_ticks", "first_cycles", "warm_mean_us", "warm_mean_cycles",
              "warm_p99_us", "warm_p99_cycles"):
        col = stats.RUN.index(k)
        flags[k] = deltas(zip(*(map(lambda r: r[col], groups[n]["trials"]) for n in names), strict=True))
    offsets = sorted({i for t, kind, *_ in seq if kind == 1
                      for i in range(t // case.block, min(t // case.block + 5, case.blocks))})
    results = {}
    for n in names:
        hz = groups[n]["hz"]
        near = [sum(samples[i][0] * case.rate > case.block * hz for i in offsets) for _, samples in rows[n]]
        counts = [trial[stats.RUN.index("misses")] for trial in groups[n]["trials"]]
        results[n] = dict(**report.compact(groups[n]), near_strike=near,
                          remaining=[t - x for t, x in zip(counts, near, strict=True)])
    ordered = dict(zip(c.REVISIONS, (groups[n] for n in names), strict=True))
    return dict(case=list(case), delta=flags, results=results, **extra({"results": ordered}))


def replay(src, out):
    plan = json.loads((src / "plan.json").read_bytes())
    end = json.loads((src / "done.json").read_bytes())
    current = sources()
    previous = {**current, "guard.py": FIRST_CAPTURE}
    require(end["files"] == c.checksums(src) and plan["seed"] == SEED and plan["pairs"] == N and
            plan["jobs"] == list(schedule()) and plan["input"] == [sha(v) for v in inputs()] and
            plan["scripts"] in (current, previous) and plan["alias"] == {c.ALIAS: c.CONTROL} and
            {n: v["revision"] for n, v in plan["builds"].items()} == c.REVISIONS, "Batch changed")
    tests = list(workload())
    groups = defaultdict(lambda: defaultdict(list))
    signals, clocks = {}, set()
    with (src / "samples.bin").open("rb") as f, (src / "runs.jsonl").open(encoding="utf8") as log:
        for j, job in enumerate(plan["jobs"]):
            i, other = job["condition"], job["other"]
            backend, case = tests[i]
            for n in job["order"]:
                line = json.loads(next(log))
                meta = line["meta"]
                clocks.add((meta["hz"], meta["msvc"]))
                require((line["index"], line["label"], line["offset"]) == (j, n, f.tell()) and
                        meta["backend"] == backend and meta["peak"] > 0 and len(clocks) == 1 and
                        signals.setdefault(i, line["pcm"]) == line["pcm"], "Invalid run")
                data = read_samples(f, case.blocks)
                meta["empty"] = read_samples(f, stats.EMPTY)
                groups[i, other][n].append((meta, data))
        require(not f.read(1) and next(log, None) is None, "Trailing samples")
    records = [dict(condition=i, backend=tests[i][0], other=b, pcm=signals[i],
                    **summary(tests[i][1], rows, (c.CONTROL, b))) for (i, b), rows in sorted(groups.items())]
    hz, compiler = clocks.pop()
    plan.pop("jobs")
    save(out, dict(plan=plan, capture=end, reducer=current, hz=hz, msvc=compiler, records=records, **header()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("record")
    r.add_argument("dir", type=Path)
    r.add_argument("--exclusive", action="store_true", required=True)
    r = sub.add_parser("replay")
    r.add_argument("dir", type=Path)
    r.add_argument("out", type=Path)
    args = p.parse_args()
    if args.mode == "record":
        record(args.dir)
    else:
        replay(args.dir, args.out)
