"""R31q. Cold process controls and delayed full-key attacks using A03 and A11."""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import platform
import random
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "phase"))
from a11 import (REPEAT, build, cases, header, now, read_samples, reduce_row,
                 require, run, save, sha, sources, stats, workload)

REVISIONS = {"r32p": "28792b5ffb145f3fac45e0058b59114240f156fc",
             "r31p": "343395634626770e59993156249754617a36f763"}
CONTROL, CANDIDATE = REVISIONS
ALIAS = "copy"
COLD = cases.Case("chord", 96000, 64, 64, 96)
SEGMENTS = {"first": (0, 1), "early": (1, 18), "transition": (18, 78), "tail": (78, 96)}
BATCHES = {"cold": 3137, "repeat": 3139}


def schedule(batch):
    rng = random.Random(BATCHES[batch])
    kinds = [("avx2", CANDIDATE), ("sse2", CANDIDATE), ("avx2", ALIAS)]
    pairs = kinds * 48 if batch == "cold" else [kinds[0]] * 2
    rng.shuffle(pairs)
    for backend, other in pairs:
        order = [CONTROL, other]
        rng.shuffle(order)
        for names in (order, list(reversed(order))):
            yield dict(backend=backend, other=other, order=names)


def stimulus(batch):
    if batch == "repeat":
        return REPEAT, workload(REPEAT, 127)
    require(batch == "cold", "Bad batch")
    return COLD, list(cases.events(COLD, []))


def scripts():
    return {**sources(), HERE.name + "/" + Path(__file__).name: build.digest(Path(__file__))}


def binaries():
    paths = {n: build.WORK / n / "bin/Release/capacity.exe" for n in REVISIONS}
    info = run.validate(paths)
    for n, meta in info.items():
        require(meta["revision"] == REVISIONS[n] and "patch" not in meta and
                meta["builder"] == build.digest(build.HERE / "build.py") and
                meta["archive"] == build.digest(build.WORK / n / "source.tar"), "Changed build")
    paths[ALIAS] = paths[CONTROL]
    return paths, info


def record(batch, dest):
    paths, info = binaries()
    case, events = stimulus(batch)
    data = run.encode(case, events)
    plan = dict(batch=batch, seed=BATCHES[batch], started=now(), builds=info, alias={ALIAS: CONTROL},
                jobs=list(schedule(batch)), case=list(case), input=sha(data), scripts=scripts(),
                system=platform.platform(), processor=os.environ.get("PROCESSOR_IDENTIFIER"),
                python=platform.python_version())
    dest.mkdir(parents=True)
    save(dest / "plan.json", plan)
    signals, clocks = {}, set()
    with (dest / "samples.bin").open("xb") as trace, (dest / "runs.jsonl").open(
            "x", encoding="utf8", newline="\n") as log:
        for i, job in enumerate(plan["jobs"]):
            name = job["backend"]
            for label in job["order"]:
                offset = trace.tell()
                meta, samples, signal = run.execute(paths[label], name, case, data, trace)
                clocks.add((meta["msvc"], meta["hz"]))
                require(len(clocks) == 1 and len(samples) == case.blocks and
                        len(meta.pop("empty")) == stats.EMPTY, "Timer or compiler mismatch")
                require(signals.setdefault(name, signal) == signal, "PCM mismatch")
                print(json.dumps(dict(i=i, label=label, offset=offset, meta=meta, pcm=sha(signal))),
                      file=log, flush=True)
            if batch != "cold" or (i + 1) % 24 == 0:
                print(now(), i + 1, len(plan["jobs"]), flush=True)
    require(binaries()[1] == info and plan["scripts"] == scripts(), "Changed while running")
    save(dest / "done.json", dict(ended=now(), files=checksums(dest)))


def checksums(src):
    return {f: build.digest(src / f) for f in ("samples.bin", "runs.jsonl", "plan.json")}


def paired_period(a, b, lo, hi, hz):
    def sums(data, column):
        return [sum(x[column] for x in s[lo:hi]) for s in data]

    def deltas(left, right):
        v = sorted(100 * (y / x - 1) for x, y in zip(left, right, strict=True))
        return [round(x, 4) for x in (stats.rank(v, 25), statistics.median(v), stats.rank(v, 75))]

    def late(data):
        return [sum(t * COLD.rate > hz * COLD.block for t, _ in s[lo:hi]) for s in data]

    def describe(data):
        return dict(total_us=stats.dist(sums(data, 0), 1e6 / hz), total_cycles=stats.dist(sums(data, 1)),
                    calls=stats.group([v for s in data for v in s[lo:hi]], COLD, hz), misses=late(data))

    counts = [0] * 4
    for x, y in zip(late(a), late(b), strict=True):
        counts[int(x > 0) + 2 * int(y > 0)] += 1
    return dict(base=describe(a), other=describe(b), miss_cross=counts,
                delta_us=deltas(sums(a, 0), sums(b, 0)), delta_cycles=deltas(sums(a, 1), sums(b, 1)))


def replay(src, out):
    plan = json.loads((src / "plan.json").read_bytes())
    end = json.loads((src / "done.json").read_bytes())
    batch = plan["batch"]
    case, events = stimulus(batch)
    require(end["files"] == checksums(src) and plan["seed"] == BATCHES[batch] and
            plan["jobs"] == list(schedule(batch)) and plan["scripts"] == scripts() and
            plan["case"] == list(case) and plan["input"] == sha(run.encode(case, events)) and
            plan["alias"] == {ALIAS: CONTROL} and
            {k: v["revision"] for k, v in plan["builds"].items()} == REVISIONS, "Changed inputs")
    signals, clocks, orders = {}, set(), defaultdict(list)
    samples = defaultdict(lambda: defaultdict(list))
    metas = defaultdict(list)
    with (src / "samples.bin").open("rb") as f, (src / "runs.jsonl").open(encoding="utf8") as log:
        for i, job in enumerate(plan["jobs"]):
            backend, other = job["backend"], job["other"]
            orders[backend, other].append(job["order"])
            for name in job["order"]:
                row = json.loads(next(log))
                meta = row["meta"]
                clocks.add((meta["msvc"], meta["hz"]))
                require(row["i"] == i and row["label"] == name and row["offset"] == f.tell() and
                        signals.setdefault(backend, row["pcm"]) == row["pcm"] and
                        meta["backend"] == backend and meta["playback"] == [0, 0, 0] and
                        meta["peak"] > 0 and len(clocks) == 1, "Invalid run metadata")
                metas[name].append(meta)
                data = read_samples(f, case.blocks)
                if batch == "cold":
                    samples[backend, other][name].append(data)
                read_samples(f, stats.EMPTY)
        require(next(log, None) is None and not f.read(1), "Trailing samples")
        msvc, hz = clocks.pop()
        if batch == "cold":
            records = [dict(backend=k[0], other=k[1], order=orders[k],
                            periods={p: paired_period(v[CONTROL], v[k[1]], *span, hz)
                                     for p, span in SEGMENTS.items()}) for k, v in samples.items()]
        else:
            job = dict(case=list(case), phase=127, names=list(REVISIONS), order=orders["avx2", CANDIDATE])
            row = dict(trace_offset=0, input=plan["input"], sha256=signals["avx2"], metas=metas)
            records = [reduce_row(f, job, row)]
    plan.pop("jobs")
    save(out, dict(**header(), plan=plan, capture=end, hz=hz, msvc=msvc, pcm=signals, records=records))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="mode", required=True)
    r = subs.add_parser("record")
    r.add_argument("batch", choices=BATCHES)
    r.add_argument("src", type=Path)
    r.add_argument("--exclusive", required=True, action="store_true")
    r = subs.add_parser("replay")
    r.add_argument("src", type=Path)
    r.add_argument("out", type=Path)
    args = p.parse_args()
    if args.mode == "record":
        record(args.batch, args.src)
    else:
        replay(args.src, args.out)
