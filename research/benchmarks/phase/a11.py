"""A11 supplementary paired experiment. Standard library and the unchanged A03 harness."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import struct
import sys
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ["ATELIER_ROOT"]).resolve() if "ATELIER_ROOT" in os.environ else next(
    p for p in HERE.parents if (p / "research/benchmarks/capacity/run.py").is_file())
HARNESS = ROOT / "research/benchmarks/capacity"
sys.path.insert(0, str(HARNESS))
import build
import cases
import formal
import report
import run
import stats

SEED = 1109
BASE = ("a0v2", "a08")
OPT = ("a05", "a08")
SAME = ("a08", "a08-copy")
REPEAT = cases.Case("repeat", 96000, 64, 88, 90000)
CHORD = cases.Case("chord", 96000, 32, 88, 3072)
FIELDS = ("first", "strike", "post1", "post2", "post3", "post4", "release", "other")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode_json(obj):
    return (json.dumps(obj, allow_nan=False, separators=(",", ":")) + "\n").encode("utf8")


def save(path, obj):
    with path.open("xb") as stream:
        stream.write(encode_json(obj))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def schedule():
    rng = random.Random(SEED)
    jobs = [(REPEAT, phase, BASE, 4) for phase in (0, 64, 127)]
    jobs += [(CHORD, 0, names, 20) for names in (OPT, SAME)]
    rng.shuffle(jobs)
    for case, phase, names, repeats in jobs:
        orders = []
        for _ in range(repeats // 2):
            order = list(names)
            rng.shuffle(order)
            orders.extend([order, order[::-1]])
        yield dict(case=list(case), phase=phase, names=list(names), order=orders)


def workload(case, phase):
    require((case == REPEAT and phase in (0, 64, 127)) or (case == CHORD and phase == 0),
            "Unexpected case or shift")
    seq = [(t + phase, kind, key, value) for t, kind, key, value in cases.events(case, [])]
    require(seq[-1][0] < case.frames and len(seq) == (120 * 176 if case == REPEAT else 88),
            "Lost event")
    return seq


def partition(case, seq):
    strikes = sorted({t // case.block for t, k, *_ in seq if k == 1})
    releases = {t // case.block for t, k, *_ in seq if k == 0}
    roles = ["other"] * case.blocks
    for i in releases:
        roles[i] = "release"
    for j, start in enumerate(strikes):
        for d in range(5):
            require(start + d < case.blocks and roles[start + d] == "other", "Overlapping windows")
            roles[start + d] = f"post{d}" if d else ("strike" if j else "first")
    # A boundary at the right edge is included, just as in A03. Keep event blocks too.
    boundary = [i * case.block // 1024 != (i + 1) * case.block // 1024 for i in range(case.blocks)]
    return roles, boundary, strikes


def read_samples(f, blocks):
    data = f.read(16 * blocks)
    require(len(data) == 16 * blocks, "Truncated samples")
    return list(struct.iter_unpack("<QQ", data))


def breakdown(case, seq, data):
    roles, boundary, strikes = partition(case, seq)
    hz = data[0][0]["hz"]
    bins = {role: [[], []] for role in FIELDS}
    windows = []
    by_run = []
    for meta, samples in data:
        require(len(samples) == len(roles) and meta["hz"] == hz, "Mismatched trial")
        counts = dict.fromkeys(FIELDS, 0)
        for role, crosses, pair in zip(roles, boundary, samples, strict=True):
            bins[role][int(crosses)].append(pair)
            counts[role] += int(pair[0] * case.rate > hz * case.block)
        by_run.append(counts)
        for i in strikes:
            chunk = samples[i:i+5]
            windows.append((sum(t for t, _ in chunk), sum(c for _, c in chunk)))
    groups = {}
    for role, two in bins.items():
        if any(two):
            groups[role] = {k: stats.group(v, case, hz) for k, v in zip(("outside", "boundary"), two) if v}
    require(sum(g[0] for b in groups.values() for g in b.values()) == len(data) * case.blocks,
            "Partition lost calls")
    return dict(groups=groups, misses_per_trial=by_run, five_block_count=len(windows),
                five_block_us=stats.dist([t for t, _ in windows], 1e6 / hz),
                five_block_cycles=stats.dist([c for _, c in windows]),
                strike_boundary_count_per_trial=sum(boundary[i] for i in strikes))


def reduce_row(f, job, row, historical=False):
    case, phase = cases.Case(*job["case"]), job["phase"]
    names, orders = job["names"], job["order"]
    seq = workload(case, phase)
    require(row["input"] == sha(run.encode(case, seq)), "Event stream mismatch")
    f.seek(row["trace_offset"])
    data = {name: [] for name in names}
    for i, order in enumerate(orders):
        for name in order:
            samples = read_samples(f, case.blocks)
            empty = read_samples(f, stats.EMPTY)
            if historical:
                source = row["results"][name]
                meta = dict(hz=source["hz"], msvc=source["msvc"])
                meta.update(zip(stats.RUN, source["trials"][i], strict=True))
                for k in ("before", "ready", "done", "construction", "playback", "destruction"):
                    meta[k] = source[k][i]
            else:
                meta = row["metas"][name][i].copy()
            require(meta["playback"] == [0, 0, 0], "Playback heap traffic")
            meta["empty"] = empty
            data[name].append((meta, samples))
    results = {n: stats.summarize(case, seq, data[n]) for n in names}
    if historical:
        require(results == row["results"], "Original summaries differ")
    details = {n: breakdown(case, seq, data[n]) for n in names}
    for n in names:
        counts = [sum(d.values()) for d in details[n]["misses_per_trial"]]
        require(counts == [t[stats.RUN.index("misses")] for t in results[n]["trials"]], "Miss accounting")
        require(sum(counts) == results[n]["groups"]["all"][1], "Pooled miss accounting")
    out = dict(**job, input=row["input"], sha256=row["sha256"], results=results, details=details,
               delta_pct=stats.paired(*(results[n] for n in names)))
    if case == CHORD:
        out["primary"] = report.primary(dict(**job, trace_offset=row["trace_offset"], results=results), f, names)
    return out


def header():
    return dict(groups=stats.GROUP, trials=stats.RUN, distributions=stats.DISTRIBUTION,
                case_fields=cases.Case._fields, memory=stats.MEMORY, heap=stats.HEAP)


def historical_check(dest, prefix):
    # report() also runs verify() for every formal batch, including the empty timer samples.
    summary = report.report(prefix)
    save(dest / "a03-recheck.json", summary)
    rows = []
    for suite, case, names in (("daily", CHORD, BASE), ("daily", CHORD, OPT), ("long", REPEAT, BASE)):
        d = build.WORK / "-".join((prefix, suite, *names))
        doc = json.loads((d / "capacity.json").read_bytes())
        row, = [r for r in doc["profiles"] if r["case"] == list(case)]
        job = dict(case=list(case), phase=0, names=list(names), order=row["order"])
        with (d / "samples.bin").open("rb") as f:
            out = reduce_row(f, job, row, True)
        out.update(seed=doc["seed"], batch=d.name, trace_sha256=doc["trace_sha256"])
        rows.append(out)
    ref = ROOT / "research/measurements/architecture/capacity.json"
    expected = build.digest(ref) if ref.is_file() else None
    actual = build.digest(dest / "a03-recheck.json")
    save(dest / "a03-detail.json", dict(**header(), rows=rows, original=expected, regenerated=actual))
    require(expected is None or actual == expected, "A03 published digest mismatch")
    print("A03", actual, "matched" if expected else "reference missing", flush=True)


def sources():
    return {p.name: build.digest(p) for p in [Path(__file__).resolve(), *(
        HARNESS / filename for filename in ("build.py", "cases.py", "formal.py", "report.py",
                                             "run.py", "stats.py", "verify.py"))]}


def measure(dest):
    paths = {n: build.WORK / n / "bin/Release/capacity.exe" for n in (*BASE, "a05")}
    info = run.validate(paths)
    for n, meta in info.items():
        require(meta["revision"] == formal.REVISIONS[n] and "patch" not in meta
                and meta["builder"] == build.digest(HARNESS / "build.py")
                and meta["archive"] == build.digest(build.WORK / n / "source.tar"), "Unexpected build")
    paths[SAME[1]] = paths["a08"]
    manifest = dict(started=now(), seed=SEED, builds=info, aliases={SAME[1]: "a08"}, scripts=sources(),
                    system=platform.platform(), processor=os.environ.get("PROCESSOR_IDENTIFIER"),
                    python=platform.python_version(), backend="avx2", jobs=list(schedule()))
    save(dest / "plan.json", manifest)
    rows, clocks, hashes = [], set(), {}
    with (dest / "samples.bin").open("xb") as trace:
        for j, job in enumerate(manifest["jobs"]):
            case = cases.Case(*job["case"])
            stream = run.encode(case, workload(case, job["phase"]))
            metas = {n: [] for n in job["names"]}
            offset, reference = trace.tell(), None
            for order in job["order"]:
                for n in order:
                    meta, samples, signal = run.execute(paths[n], "avx2", case, stream, trace)
                    require(len(samples) == case.blocks and len(meta.pop("empty")) == stats.EMPTY, "Wire format")
                    clocks.add((meta["hz"], meta["msvc"]))
                    require(len(clocks) == 1, "Clock or compiler changed")
                    if reference is None:
                        reference = signal
                    require(reference == signal, "Signal differs within phase")
                    metas[n].append(meta)
                    del samples, signal
            digest = sha(reference)
            del reference
            require(hashes.setdefault(sha(stream), digest) == digest, "Different PCM across identical inputs")
            row = dict(trace_offset=offset, input=sha(stream), sha256=digest, metas=metas)
            rows.append(row)
            trace.flush()
            save(dest / f"row-{j}.json", row)
            print(now(), case.mode, job["phase"], job["names"], flush=True)
    save(dest / "record.json", dict(finished=now(), plan=build.digest(dest / "plan.json"),
                                   trace=build.digest(dest / "samples.bin"), rows=rows))


def replay(src, dest, historical):
    plan = json.loads((src / "plan.json").read_bytes())
    rec = json.loads((src / "record.json").read_bytes())
    require(plan["jobs"] == list(schedule()) and plan["seed"] == SEED and plan["scripts"] == sources(),
            "Wrong schedule or scripts")
    require(rec["plan"] == build.digest(src / "plan.json") and rec["trace"] == build.digest(src / "samples.bin"),
            "Changed manifest or samples")
    refs = {}
    if historical:
        for r in json.loads(historical.read_bytes())["rows"]:
            require(refs.setdefault(r["input"], r["sha256"]) == r["sha256"], "Historical PCM mismatch")
    rows = []
    with (src / "samples.bin").open("rb") as f:
        for j, (job, row) in enumerate(zip(plan["jobs"], rec["rows"], strict=True)):
            require(row == json.loads((src / f"row-{j}.json").read_bytes()), "Row mismatch")
            require(f.tell() == row["trace_offset"], "Wrong offset")
            if historical and not job["phase"]:
                require(refs.get(row["input"]) == row["sha256"], "A03/A11 signal mismatch")
            rows.append(reduce_row(f, job, row))
        require(not f.read(1), "Trailing samples")
    save(dest / "a11-detail.json", dict(**header(), rows=rows, record=build.digest(src / "record.json"),
                                        historical=build.digest(historical) if historical else None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("a03", "measure", "replay"))
    parser.add_argument("dest", type=Path)
    parser.add_argument("--prefix", default="formal")
    parser.add_argument("--src", type=Path)
    parser.add_argument("--historical", type=Path)
    args = parser.parse_args()
    if args.action == "replay" and not args.src:
        parser.error("replay needs --src")
    args.dest.mkdir(parents=True, exist_ok=False)
    if args.action == "a03":
        historical_check(args.dest, args.prefix)
    elif args.action == "measure":
        measure(args.dest)
    else:
        replay(args.src, args.dest, args.historical)


if __name__ == "__main__":
    main()
