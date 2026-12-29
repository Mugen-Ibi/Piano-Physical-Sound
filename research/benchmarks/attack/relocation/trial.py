"""R39u. Paired AVX2 relocation trial. No timing unless record --exclusive."""
import argparse
import json
import os
from pathlib import Path
import platform
import random
import re
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import linked as q
import locations
from a11 import require, save, sha, now, build, stats

ROOT = HERE.parents[3]
WORK = ROOT / "artifacts/rd07/relocation39"
LAYOUT = ROOT / "artifacts/rd07/layout39/final"
REFERENCE = ROOT / "research/measurements/rd07/r39r-long.json"
EVIDENCE = HERE.parent / "layout/evidence.json"
PLAN = ROOT / "docs/rd07/link-trial-plan.md"
SEED = 3959
RELINKS = ("archive", "order", "pad")
ARMS = ("original", *RELINKS, "self")
CASE = q.REPEAT
NAME = "repeat127"
STREAM = q.events(NAME, CASE)
BACKEND = "avx2"


def schedule():
    rng = random.Random(SEED)
    arms = list(ARMS)
    rng.shuffle(arms)
    shifts = [*range(len(arms)), rng.randrange(len(arms))]
    rng.shuffle(shifts)
    orientations = [True, False] * 3
    rng.shuffle(orientations)
    for block, (shift, first) in enumerate(zip(shifts, orientations, strict=True)):
        forward = arms[shift:] + arms[:shift]
        for half, ab in enumerate((first, not first)):
            for arm in (forward if ab else reversed(forward)):
                yield dict(round=2 * block + half, arm=arm, order="AB" if ab else "BA")


def paths():
    original = {side: build.WORK / tag / "bin/Release/capacity.exe"
                for side, tag in zip("AB", q.VERSIONS, strict=True)}
    return {"original": original, "self": dict.fromkeys("AB", original["A"]),
            **{arm: {s: LAYOUT / f"{arm}{s}.exe" for s in "AB"} for arm in RELINKS}}


def manifest():
    require(ROOT == q.ROOT == build.ROOT, "Wrong root")
    ref = json.loads(REFERENCE.read_bytes())
    old = ref["plan"]
    scripts = q.harness()
    require(all(old["scripts"][k] == h for k, h in scripts.items()), "Different A03/R39q sources")
    require(old["cases"][NAME] == list(CASE) and sha(q.run.encode(CASE, STREAM)) == old["input"][NAME],
            "Different input")
    pcm, = {row["digest"] for row in ref["results"] if row["name"] == NAME and row["backend"] == BACKEND}
    evidence = json.loads(EVIDENCE.read_bytes())
    require(evidence == json.loads((LAYOUT / "evidence.json").read_bytes()), "R39t evidence mismatch")
    expected = {}
    for side, tag in zip("AB", q.VERSIONS, strict=True):
        meta = old["builds"][tag]
        require(meta["revision"] == q.VERSIONS[tag] and "patch" not in meta and
                json.loads((build.WORK / tag / "build.json").read_bytes()) == meta and
                build.digest(build.WORK / tag / "source.tar") == meta["archive"] and
                meta["probe"]["capacity.cpp"] == build.digest(build.HERE / "capacity.cpp"),
                "Different original build")
        expected[side] = meta["executable"]
    binaries = {}
    for arm, pair in paths().items():
        binaries[arm] = {}
        for i, (side, path) in enumerate(pair.items()):
            digest = build.digest(path)
            wanted = evidence[arm]["sha256"][i] if arm in RELINKS else expected["A" if arm == "self" else side]
            require(digest == wanted, f"Unexpected executable {path}")
            binaries[arm][side] = dict(path=path.relative_to(ROOT).as_posix(), sha256=digest,
                                       size=path.stat().st_size)
    require(binaries["order"]["B"]["sha256"] == binaries["pad"]["B"]["sha256"], "B control differs")
    scripts.update({p.name: build.digest(p) for p in (Path(__file__), Path(locations.__file__), PLAN,
                                                       REFERENCE, EVIDENCE)})
    return dict(seed=SEED, jobs=list(schedule()), backend=BACKEND, case=list(CASE), input=old["input"][NAME],
                pcm=pcm, hz=ref["hz"], msvc=ref["msvc"], scripts=scripts, binaries=binaries,
                revisions=q.VERSIONS, layout={k: evidence[k] for k in RELINKS})


def validate(plan, row, i, job, side, offset):
    meta = row["meta"]
    require(row["index"] == i and row["side"] == side and row["offset"] == offset and
            row["exe"] == plan["binaries"][job["arm"]][side]["sha256"] and
            row["input"] == plan["input"] and row["pcm"] == plan["pcm"] and
            meta["backend"] == BACKEND and meta["msvc"] == plan["msvc"] and meta["hz"] == plan["hz"]
            and meta["playback"] == [0, 0, 0] and 0 < meta["peak"] <= .992, "Trial identity mismatch")


def record(dest):
    plan = manifest()
    dest.mkdir(parents=True)
    save(dest / "plan.json", dict(protocol=plan, started=now(), system=platform.platform(),
                                  python=platform.python_version(), processor=os.getenv("PROCESSOR_IDENTIFIER"),
                                  cpus=os.cpu_count()))
    with (dest / "samples.bin").open("xb") as trace, (dest / "runs.jsonl").open("x", encoding="utf8",
                                                                               newline="\n") as log:
        for i, job in enumerate(plan["jobs"]):
            for side in job["order"]:
                spec = plan["binaries"][job["arm"]][side]
                exe = ROOT / spec["path"]
                data = q.run.encode(CASE, STREAM)
                digest, score = build.digest(exe), sha(data)
                require((digest, score) == (spec["sha256"], plan["input"]), "Changed before launch")
                offset, started = trace.tell(), now()
                meta, samples, pcm = q.run.execute(exe, BACKEND, CASE, data, trace)
                require(len(samples) == CASE.blocks and len(meta.pop("empty")) == stats.EMPTY,
                        "Wrong callback count")
                row = dict(index=i, side=side, offset=offset, exe=digest, input=score, pcm=sha(pcm),
                           meta=meta, started=started, ended=now())
                del pcm, samples
                validate(plan, row, i, job, side, offset)
                print(json.dumps(row, allow_nan=False), file=log, flush=True)
            print(now(), i + 1, len(plan["jobs"]), flush=True)
    require(plan == manifest(), "Changed during capture")
    save(dest / "done.json", dict(ended=now(), files=q.confirm.checksums(dest)))


def distribution(values):
    return dict(values=values, total=sum(values), median=median(values), mean=sum(values) / len(values),
                positive=sum(v > 0 for v in values), negative=sum(v < 0 for v in values))


def describe_delta(values, ab):
    strata = {name: distribution([v for v, first in zip(values, ab, strict=True) if first == side])
              for name, side in (("AB", True), ("BA", False))}
    balanced = [(a + b) / 2 for a, b in zip(values[::2], values[1::2], strict=True)]
    return dict(all=distribution(values), **strata, mirror_mean=distribution(balanced))


def contrasts(rounds, ab):
    def compute(row):
        dif = {arm: b - a for arm, (a, b) in row.items()}
        a, b = [p - o for o, p in zip(row["order"], row["pad"], strict=True)]
        return {**dif, "original_minus_pad": dif["original"] - dif["pad"],
                "original_minus_archive": dif["original"] - dif["archive"],
                "archive_minus_order": dif["archive"] - dif["order"],
                "order_minus_pad": dif["order"] - dif["pad"],
                "padA_minus_orderA": a, "padB_minus_orderB": b}

    by_round = [compute(row) for row in rounds]
    return {key: describe_delta([row[key] for row in by_round], ab) for key in by_round[0]}


def replay(src):
    done = json.loads((src / "done.json").read_bytes())
    info = json.loads((src / "plan.json").read_bytes())
    plan = info["protocol"]
    require(done["files"] == q.confirm.checksums(src) and plan == manifest(), "Changed plan or evidence")
    groups = {arm: [] for arm in ARMS}
    tables = {arm: [] for arm in ARMS}
    rounds, ab = [], []
    classes = locations.classify(CASE, STREAM)
    with (src / "samples.bin").open("rb") as raw, (src / "runs.jsonl").open(encoding="utf8") as log:
        for i, job in enumerate(plan["jobs"]):
            arm = job["arm"]
            if job["round"] == len(rounds):
                rounds.append({})
                ab.append(job["order"] == "AB")
            data, trial = {}, {}
            for side in job["order"]:
                row = json.loads(next(log))
                validate(plan, row, i, job, side, raw.tell())
                meta = row["meta"]
                data[side] = q.read_samples(raw, CASE.blocks)
                meta["empty"] = q.read_samples(raw, stats.EMPTY)
                trial[side] = q.describe(NAME, CASE, STREAM, meta, data[side])
            groups[arm].append((trial["A"], trial["B"], ab[-1]))
            table = locations.cross(CASE, plan["hz"], *classes, data["A"], data["B"])
            tables[arm].append(table)
            counts = [trial[s]["metrics"]["misses"] for s in "AB"]
            require(counts == locations.account(table), "Window count mismatch")
            rounds[-1][arm] = counts
        require(not raw.read(1) and next(log, None) is None, "Trailing data")
    results = {k: dict(**q.summarize(NAME, pairs), trials=pairs, windows=locations.pooled(tables[k]),
                       per_round=tables[k]) for k, pairs in groups.items()}
    return dict(plan=info, done=done, launches=2 * len(plan["jobs"]), calls=2 * len(plan["jobs"]) * CASE.blocks,
                results=results, rounds=rounds, deadlines=contrasts(rounds, ab), window_fields=locations.TOTALS,
                **q.header())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("check")
    for mode in ("record", "replay", "verify"):
        p = sub.add_parser(mode)
        p.add_argument("name")
        if mode == "record":
            p.add_argument("--exclusive", action="store_true", required=True)
    args = parser.parse_args()
    if args.mode == "check":
        print(json.dumps(manifest(), indent=2))
        return
    require(re.fullmatch(r"[a-zA-Z0-9_-]+", args.name), "Use a new simple run name")
    dest = WORK / args.name
    require(dest.resolve().parent == WORK.resolve(), "Unexpected directory")
    if args.mode == "record":
        record(dest)
    else:
        report = replay(dest)
        out = WORK / (args.name + ".json")
        if args.mode == "verify":
            from a11 import encode_json
            require(encode_json(report) == out.read_bytes(), "Saved summary differs")
        else:
            save(out, report)
        print(out, build.digest(out))
        for k, result in report["results"].items():
            print(k, result["misses"], result["worse"], result["flags"])
        print(report["deadlines"]["original_minus_pad"])


if __name__ == "__main__":
    main()
