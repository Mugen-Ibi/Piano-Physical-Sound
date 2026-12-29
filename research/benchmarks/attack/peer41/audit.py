"""Independent offline R41 audit. No benchmark modules or executions."""
import argparse
import json
import random
from collections import defaultdict
from hashlib import sha256
from itertools import product
from math import isclose
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[4]
ISO = ROOT / "artifacts/rd07/r41/isolation"
REC = ISO / "record"
CASES = [(k, b, s) for s, k, b in product(range(3), (64, 88), (32, 64, 192))]
ARMS = ("carry", "first", "both", "self")
METRICS = ("cycles", "us", "transition_cycles", "tail_cycles", "press_cycles", "block_cycles",
           "transition_us", "tail_us", "early_cycles", "middle_cycles")
HASH = "a3c7d74410e776af3e972b7efbdfd2c6b7af838e68c522f63156c11e752dd4c7"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def validate(rec, proof_path, archived):
    done = read(rec / "done.json")
    plan = read(rec / "plan.json")
    setup = plan["setup"]
    proof = read(proof_path)
    assert done["output"] == digest(rec / "runs.jsonl") == HASH
    assert done["plan"] == digest(rec / "plan.json")
    assert setup["proof"] == digest(proof_path)
    assert setup["timer"] == digest(ROOT / "research/benchmarks/attack/next/pilot.py")
    assert proof["revision"] == "9508a84c37f7f6d518bffc552e02bc65a8e7d9af"
    assert proof["ended"] <= plan["started"] <= done["ended"]
    assert proof["inputs"] == setup["inputs"] and proof["scripts"] == setup["scripts"]
    for file, h in (proof["scripts"]["current"] | proof["scripts"]["r31"]).items():
        base = ROOT / "research" if file.startswith(("benchmarks/", "tools/", "measurements/")) else ROOT
        assert digest(base / file) == h, file
    if not archived:
        for model, info in setup["inputs"].items():
            folder = ISO / model
            assert digest(folder / "build.json") == info["proof"]
            assert digest(folder / "patch.diff") == info["patch"]
            build = read(folder / "build.json")
            assert build["source"]["commit"] == proof["revision"]
            assert digest(folder / "first_strings.cpp") == build["instrumented"]
            for file, h in build["tree"].items():
                assert digest(folder / "tree/engine" / file) == h, file
            for kind, h in info["binaries"].items():
                assert digest(folder / "obj/Release" / build["binaries"][kind]["file"]) == h
    assert set(proof["tests"]) == set(ARMS[:-1])
    check = proof["tests"]["first"]
    assert all(x == check for x in proof["tests"].values())
    assert check["solver"] == proof["base"]
    counts = proof["base"]["check_sse2"]
    assert counts == proof["base"]["check_avx2"] and counts["total"] == 1000000 and min(counts.values()) > 0
    assert len(check["standard"]) == 54 and len(check["edge"]) == 36
    assert {(tuple(x["case"]), x["kind"]) for x in check["standard"]} == set(
        product(CASES, ("full", "record", "sse_record")))
    assert {(x["kind"], x["rate"], x["partition"]) for x in check["edge"]} == set(
        product(("edges", "sse_edges"), (44100, 48000, 96000), range(6)))
    pcm = {tuple(x["case"]): x["sha256"] for x in check["standard"] if x["kind"] == "full"}
    assert (setup["seed"], setup["pairs"], setup["count"]) == (4111, 8, 7)
    assert setup["transitions"] == [[1152, 4992], [4992, 6144]]
    rng = random.Random(4111)
    jobs = []
    for case, arm in product(CASES, ARMS):
        order = ["base", arm]
        for i in range(8):
            if i % 2:
                order.reverse()
            else:
                rng.shuffle(order)
            jobs.append(dict(case=list(case), arm=arm, index=i, order=order.copy()))
    rng.shuffle(jobs)
    assert jobs == setup["jobs"]
    return jobs, pcm, setup["inputs"]


def decode(row, block):
    assert row["hz"] == 10000000 and len(row["raw"]) == 7
    result = []
    for x in row["raw"]:
        assert len(x) == 14 and all(type(n) is int and n > 0 for n in x)
        ticks = x[1] + x[3]
        values = (x[0]+x[2], ticks/10, x[8], x[10], x[0], x[2], x[9]/10, x[11]/10, x[4], x[6])
        result.append(dict(zip(METRICS, values, strict=True), late=int(ticks * 96000 > block * row["hz"])))
    return result


def collect(archived=False):
    rec = ROOT / "research/measurements/rd07/first-step-capture" if archived else REC
    proof_path = ROOT / "research/measurements/rd07/first-step-proof.json" if archived else ISO / "proof.json"
    jobs, pcm, inputs = validate(rec, proof_path, archived)
    rows = list(map(json.loads, (rec / "runs.jsonl").read_bytes().splitlines()))
    assert len(rows) == 2 * len(jobs) == 1152
    groups = defaultdict(list)
    for i, job in enumerate(jobs):
        k, b, s = case = tuple(job["case"])
        assert all(end % b == 0 for end in (384, 1152, 4992, 6144))
        arm = job["arm"]
        pair = dict(number=i, index=job["index"], leading=job["order"][0])
        for pos, label in enumerate(job["order"]):
            row = rows[2*i+pos]
            assert (row["number"], row["label"], row["sha"]) == (i, label, pcm[case])
            assert row["exe"] == inputs["base" if label == "self" else label]["binaries"]["full"]
            pair[label] = decode(row, b)
        groups[arm, case].append(pair)
    return groups


def summarize(arm, case, pairs):
    pairs.sort(key=lambda p: p["index"])
    assert len(pairs) == 8 and sum(p["leading"] == "base" for p in pairs) == 4
    record = dict(arm=arm, case=case, numbers=[p["number"] for p in pairs])
    for mode, span in (("initial", slice(0, 1)), ("repeat", slice(1, 7)), ("all", slice(None))):
        section = record[mode] = {}
        for label in ("base", arm):
            trials = [p[label][span] for p in pairs]
            misses = [sum(x["late"] for x in run) for run in trials]
            section[label] = dict(late=sum(misses), by_run=misses,
                                  maximum={m: max(x[m] for run in trials for x in run) for m in METRICS})
        section["worse"] = sum(a < b for a, b in zip(section["base"]["by_run"], section[arm]["by_run"]))
        if mode == "all":
            continue
        for m in METRICS:
            def value(p, label):
                return median(x[m] for x in p[label][span])
            delta = [100 * (value(p, arm) / value(p, "base") - 1) for p in pairs]
            section[m] = dict(median=median(delta), shorter=sum(d < 0 for d in delta), pairs=delta,
                              order=[median(d for d, p in zip(delta, pairs) if p["leading"] == label)
                                     for label in ("base", arm)])
    return record


def screen(data, arm, scenarios):
    rows = [r for (a, c), r in data.items() if a == arm and c[2] in scenarios]
    out = {}
    for mode in ("initial", "repeat", "all"):
        stats = out[mode] = {}
        stats["late"] = [sum(r[mode][l]["late"] for r in rows) for l in ("base", arm)]
        stats["max_us"] = [max(r[mode][l]["maximum"]["us"] for r in rows) for l in ("base", arm)]
        stats["warning"] = [r["case"] for r in rows if r[mode]["worse"] >= 5 and
                            r[mode]["base"]["late"] < r[mode][arm]["late"]]
        if mode != "all":
            for m in METRICS:
                values = [r[mode][m]["median"] for r in rows]
                stats[m] = median(values)
                stats["max_" + m] = max(values)
            stats["faster"] = sum(r[mode]["cycles"]["median"] < 0 for r in rows)
            stats["cycles_by_order"] = [median(r[mode]["cycles"]["order"][i] for r in rows)
                                        for i in (0, 1)]
            stats["omit_one_case"] = [median(r[mode]["cycles"]["median"] for r in rows if r is not omit)
                                      for omit in rows]
            stats["flip"] = [r["case"] for r in rows if min(r[mode]["cycles"]["order"]) < 0 <
                             max(r[mode]["cycles"]["order"])]
    return out


def compare(data):
    published = read(ROOT / "research/measurements/rd07/first-step.json")["cases"]
    assert len(published) == len(data) == 72
    assert {(r["arm"], tuple(r["case"])) for r in published} == set(data)
    for r in published:
        a = r["arm"]
        row = data[a, tuple(r["case"])]
        for m in METRICS[:4]:
            x, y = row["repeat"][m], r["changes"][m]
            assert isclose(x["median"], y["median"], abs_tol=1e-9) and x["shorter"] == y["shorter"]
            assert all(isclose(i, j, abs_tol=1e-9) for i, j in zip(x["order"], y["first"], strict=True))
            for label, orig in (("base", "baseline"), (a, "candidate")):
                assert row["all"][label]["by_run"] == r[orig]["by_run"]
                for mode, prefix in (("all", ""), ("initial", "cold_")):
                    assert isclose(row[mode][label]["maximum"][m], r[orig]["data"][prefix+m]["maximum"])


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--archive", action="store_true",
                     help="Verify checked-in timing data only. Does not inspect local binaries or build trees.")
    args = cli.parse_args()
    data = {k: summarize(*k, v) for k, v in collect(args.archive).items()}
    scopes = dict(normal=[0, 1], attack=[0], restrike=[1], shift=[2], total=[0, 1, 2])
    result = {a: {name: screen(data, a, s) for name, s in scopes.items()} for a in ARMS}
    for a in ARMS:
        normal, total = (result[a][s]["repeat"] for s in ("normal", "total"))
        result[a]["passes"] = (normal["faster"] >= 10 and normal["cycles"] <= -2 and
                               normal["cycles"] < result["self"]["normal"]["repeat"]["cycles"] and
                               max(total["max_" + m] for m in ("cycles", "transition_cycles", "tail_cycles")) <= 3)
    compare(data)
    output = dict(sha256=HASH, summary=result, cases=list(data.values()))
    if args.archive:
        output["scope"] = "Archived timings only. Build trees and executables not examined."
    print(json.dumps(output, indent=1))


if __name__ == "__main__":
    main()
