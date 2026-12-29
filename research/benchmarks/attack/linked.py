"""R39q. Paired A03 measurements on final linked probes with in-order identity checks."""
import argparse
from collections import defaultdict
from itertools import groupby, product
import json
import math
from pathlib import Path
import platform
import random
import statistics

import confirm
from a11 import (ROOT, REPEAT, build, cases, header, now, read_samples,
                 require, run, save, sha, stats, workload)

BASE, OTHER, SAME = "r39base", "r39q", "self"
VERSIONS = {BASE: "343395634626770e59993156249754617a36f763",
            OTHER: "9508a84c37f7f6d518bffc552e02bc65a8e7d9af"}
SEEDS = dict(cold=3923, short=3929, long=3931)
PAIRS = dict(cold=96, short=20, long=4)
PLAN = ROOT / "docs/rd07/sse-plan.md"


def moving(hz, frames):
    one, = (c for c in cases.cases("grid", 0) if c[:4] == ("moving", hz, frames, 8))
    return one


def profiles(batch):
    if batch == "cold":
        return {"cold": confirm.COLD}
    if batch == "short":
        return dict(held=cases.Case("chord", 96000, 32, 88, 3072),
                    small=cases.Case("chord", 48000, 64, 64, 1536),
                    moving=cases.Case("moving", 48000, 64, 8, 1536),
                    m128=moving(88200, 128), m1024=moving(48000, 1024),
                    shift=cases.Case("shift", 48000, 64, 16, 1536),
                    one=cases.Case("moving", 44100, 1, 8, 44100))
    require(batch == "long", "Bad test family")
    return {"repeat0": REPEAT, "repeat127": REPEAT}


def events(name, case):
    if case.mode == "repeat":
        return workload(case, int(name.removeprefix("repeat")))
    if case.mode != "shift":
        return list(cases.events(case, []))
    stream = []
    step = case.rate // 10
    for i, t in enumerate(range(0, case.frames, step)):
        t += i % 2
        stream.append((t, 2, 67, (0, 127, 45, 96)[i % 4]))
        for j in range(case.keys):
            stream.append((t, 1, 21 + 37 * j % 88, (50, 116, 76, 20)[i % 4]))
        end = t + step * 3 // 4
        if end < case.frames:
            for j in range(case.keys):
                stream.append((end, 0, 21 + 37 * j % 88, 0))
    return stream


def jobs(batch):
    rng = random.Random(SEEDS[batch])
    blocks = list(product(profiles(batch), ("sse2", "avx2"), (OTHER, SAME))) * (PAIRS[batch] // 2)
    rng.shuffle(blocks)
    for case, backend, alt in blocks:
        order = [BASE, alt]
        rng.shuffle(order)
        for pair in (order, order[::-1]):
            yield dict(case=case, backend=backend, other=alt, order=pair)


def harness():
    return {**confirm.scripts(), "linked.py": build.digest(Path(__file__)), "plan": build.digest(PLAN)}


def binaries():
    paths = {k: build.WORK / k / "bin/Release/capacity.exe" for k in VERSIONS}
    meta = run.validate(paths)
    for label, record in meta.items():
        require(record["revision"] == VERSIONS[label] and "patch" not in record and
                record["builder"] == build.digest(build.HERE / "build.py") and
                record["archive"] == build.digest(build.WORK / label / "source.tar"), "Unexpected experiment")
    paths[SAME] = paths[BASE]
    return paths, meta


def inputs(batch):
    return {name: sha(run.encode(case, events(name, case))) for name, case in profiles(batch).items()}


def verify_binary(label, program, builds, data, expected):
    binary = build.digest(program)
    identity = sha(data)
    require(binary == builds[BASE if label == SAME else label]["executable"] and identity == expected,
            "Executable or input changed before launch")
    return binary, identity


def record(dest, batch):
    paths, builds = binaries()
    dest.mkdir(parents=True)
    plan = dict(test=batch, started=now(), builds=builds, seed=SEEDS[batch], jobs=list(jobs(batch)),
                input=inputs(batch), cases=profiles(batch), system=platform.platform(),
                python=platform.python_version(), scripts=harness())
    save(dest / "plan.json", plan)
    signals, clocks = {}, set()
    with (dest / "samples.bin").open("xb") as trace, (dest / "runs.jsonl").open(
            "x", encoding="utf8", newline="\n") as log:
        for index, job in enumerate(plan["jobs"]):
            name, backend = job["case"], job["backend"]
            case = plan["cases"][name]
            for label in job["order"]:
                offset = trace.tell()
                program = paths[label]
                data = run.encode(case, events(name, case))
                exe, score = verify_binary(label, program, builds, data, plan["input"][name])
                meta, samples, pcm = run.execute(program, backend, case, data, trace)
                digest = sha(pcm)
                clocks.add((meta["hz"], meta["msvc"]))
                require(len(clocks) == 1 and len(samples) == case.blocks and len(meta.pop("empty")) == stats.EMPTY
                        and digest == signals.setdefault((name, backend), digest),
                        "Timer, frame count or waveform changed")
                print(json.dumps(dict(index=index, label=label, offset=offset, exe=exe, score=score,
                                      meta=meta, pcm=digest)), file=log, flush=True)
            if (index + 1) % (2 if batch == "long" else 16) == 0:
                print(now(), index + 1, len(plan["jobs"]), flush=True)
    require(binaries()[1] == builds and harness() == plan["scripts"], "Changed files")
    save(dest / "done.json", dict(ended=now(), files=confirm.checksums(dest)))


def describe(name, case, stream, meta, data):
    hz = meta["hz"]
    late = [t * case.rate > hz * case.block for t, _ in data]
    warm = math.ceil(.3 * case.rate / case.block)
    metrics = dict(first_us=data[0][0] * 1.e6 / hz, first_cycles=data[0][1],
                   first_late=int(late[0]), misses=sum(late),
                   streak=max((sum(1 for _ in group) for flag, group in groupby(late) if flag), default=0))
    out = dict(all=stats.group(data, case, hz), cpu_pct=meta["cpu100"] * 1.e-5 * case.rate / case.frames,
               memory=meta["done"], heap=meta["playback"], clock=stats.group(meta["empty"], case, hz),
               metrics=metrics)
    if name == "cold":
        for phase, (left, right) in confirm.SEGMENTS.items():
            out[phase] = stats.group(data[left:right], case, hz)
        return out

    t = stats.trial(case, meta, data, warm)
    by = dict(zip(stats.RUN, t, strict=True))
    require((by["misses"], by["max_consecutive"]) == (metrics["misses"], metrics["streak"]),
            "Inconsistent deadline checks")
    out.update(trial=t, warm=stats.group(data[warm:], case, hz))
    metrics.update({k: v for k, v in by.items() if k.startswith("warm_")})
    metrics["warm_misses"] = sum(late[warm:])
    strikes = sorted({t // case.block for t, kind, *_ in stream if kind == 1})
    near = {j for i in strikes for j in range(i, min(case.blocks, i + 5))}
    out.update(strike=stats.group([data[i] for i in strikes], case, hz),
               strike_with_miss=sum(any(late[i:i+5]) for i in strikes),
               near_miss=sum(late[i] for i in near), attacks=len(strikes))
    return out


def relative(pairs, key):
    def val(first):
        return [100 * (y["metrics"][key] / x["metrics"][key] - 1) for x, y, f in pairs
                if first is None or first == f]
    v = val(None)
    return dict(median=statistics.median(v), down=sum(q < 0 for q in v), up=sum(q > 0 for q in v),
                baseline_first=statistics.median(val(True)), other_first=statistics.median(val(False)),
                paired=v)


def summarize(name, pairs):
    cold = name == "cold"
    n = len(pairs)
    fields = ["first_us", "first_cycles"]
    if not cold:
        fields.extend("warm_" + k for k in ("mean_us", "mean_cycles", "p99_us", "p99_cycles"))
    rel = {k: relative(pairs, k) for k in fields}
    deltas = [y["metrics"]["misses"] - x["metrics"]["misses"] for x, y, _ in pairs]
    late = [sum(pair[i]["metrics"]["misses"] for pair in pairs) for i in (0, 1)]
    more = sum(x > 0 for x in deltas)
    less = sum(x < 0 for x in deltas)

    def both(k, bound):
        return all(rel[k + kind]["median"] > bound for kind in ("us", "cycles"))

    flags = dict(mean=both("first_" if cold else "warm_mean_", 3.),
                 p99=not cold and both("warm_p99_", 10.), deadlines=more > n // 2 and late[1] > late[0])
    return dict(n=n, changes=rel, misses=late, worse=more, fewer=less, flags=flags)


def replay(src):
    plan = json.loads((src / "plan.json").read_bytes())
    done = json.loads((src / "done.json").read_bytes())
    batch = plan["test"]
    profiles_ = profiles(batch)
    require(done["files"] == confirm.checksums(src) and plan["scripts"] == harness()
            and plan["seed"] == SEEDS[batch] and plan["input"] == inputs(batch)
            and plan["jobs"] == list(jobs(batch))
            and plan["cases"] == {k: list(v) for k, v in profiles_.items()}
            and {k: m["revision"] for k, m in plan["builds"].items()} == VERSIONS, "Plan or evidence changed")
    signals, clocks, records = {}, set(), defaultdict(list)
    with (src / "runs.jsonl").open(encoding="utf8") as lines, (src / "samples.bin").open("rb") as raw:
        log = map(json.loads, lines)
        for i, job in enumerate(plan["jobs"]):
            name, backend, alt = job["case"], job["backend"], job["other"]
            case = profiles_[name]
            pair = {}
            for label in job["order"]:
                r = next(log)
                m = r["meta"]
                clocks.add((m["hz"], m["msvc"]))
                actual = BASE if label == SAME else label
                require(r["label"] == label and r["index"] == i and r["offset"] == raw.tell()
                        and r["exe"] == plan["builds"][actual]["executable"] and r["score"] == plan["input"][name]
                        and signals.setdefault((name, backend), r["pcm"]) == r["pcm"]
                        and m["playback"] == [0, 0, 0] and m["peak"] > 0
                        and m["backend"] == backend and len(clocks) == 1, "Trial failed integrity check")
                samples = read_samples(raw, case.blocks)
                m["empty"] = read_samples(raw, stats.EMPTY)
                pair[label] = describe(name, case, events(name, case), m, samples)
            records[name, backend, alt].append((pair[BASE], pair[alt], job["order"][0] == BASE))
        require(not raw.read(1) and next(log, None) is None, "Unexpected trailing data")

    results = [dict(name=name, backend=backend, other=alt, digest=signals[name, backend],
                    trials=pairs_, **summarize(name, pairs_))
               for (name, backend, alt), pairs_ in sorted(records.items())]
    hz, msvc = clocks.pop()
    plan.pop("jobs")
    return dict(plan=plan, done=done, hz=hz, msvc=msvc, results=results, **header())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("batch", choices=SEEDS)
    rec.add_argument("dir", type=Path)
    rec.add_argument("--exclusive", action="store_true", required=True)
    check = sub.add_parser("replay")
    check.add_argument("dir", type=Path)
    check.add_argument("out", type=Path)
    args = p.parse_args()
    if args.mode == "record":
        record(args.dir, args.batch)
    else:
        result = replay(args.dir)
        save(args.out, result)
        for row in result["results"]:
            prefix = "first_" if row["name"] == "cold" else "warm_mean_"
            delta = [round(row["changes"][prefix + m]["median"], 3) for m in ("us", "cycles")]
            print(row["backend"], row["name"], row["other"], delta, row["misses"], row["flags"])
