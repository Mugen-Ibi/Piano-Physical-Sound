"""R38n offline check of R38l and R38m. Standard library only, no launches."""

import hashlib
import json
import math
import random
import struct
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[4]
RD = ROOT / "artifacts/rd07"
COST = RD / "free-cost38/prep1/first"
LONG = RD / "free-check38/first"
PUB = ROOT / "research/measurements/rd07"
OUT = RD / "free-peer38/audit.json"
MODELS = ["control", "D1", "L1", "V1", "D3", "V3"]
PAIRS = ["V1-D1", "V3-D3", "L1-D1", "V1-L1"]
PHASES = ["initial", "retrigger", "early", "free", "release"]
KEY_PHASES = ["strike", "contact", "transition", "next", "ring", "retrigger"]
MIDIS = [21, 40, 64, 96]
HZ = 10_000_000


def read(file):
    return json.loads(file.read_bytes())


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def check_files(folder, suffix=""):
    done = read(folder / "done.json")
    for name, value in done["files"].items():
        assert digest(folder / (name + suffix)) == value, name
    return done


def input_hash(rate, keys):
    frames = rate * 512 // 1000
    notes = [(60 - 21 + 35 * i) % 88 + 21 for i in range(keys)]
    assert len(set(notes)) == keys
    lines = [f"{rate} 64 {frames // 64} 0 {8 * keys + 6}", "0 2 64 127"]
    for time, force, soft in [(0, 112, 0), (128, 75, 127), (256, 127, 0), (384, 37, 64)]:
        on, off = time * rate // 1000, (time + 96) * rate // 1000
        lines.append(f"{on} 2 67 {soft}")
        lines.extend(f"{on} 1 {n} {force}" for n in notes)
        lines.extend(f"{off} 0 {n} 0" for n in notes)
    lines.append(f"{480 * rate // 1000} 2 64 0")
    return hashlib.sha256(("\n".join(lines) + "\n").encode("ascii")).hexdigest()


def jobs():
    cases = [(w, r, k) for w in ["sse2", "avx2"] for r in [0, 48000, 96000]
             for k in ([1, 8, 88] if r else [0])]
    rng = random.Random(3812)
    for t in range(0, 8, 2):
        row = [[*c, n] for c in rng.sample(cases, 14) for n in rng.sample(MODELS, 6)]
        yield from ([t, *j] for j in row)
        yield from ([t + 1, *j] for j in reversed(row))


def batch(blob, inv):
    h = struct.unpack_from("<9I", blob)
    assert h == (0x38334C52, {"sse2": 4, "avx2": 8}[inv["width"]], 32, 64,
                 inv["key_bytes"], inv["bank_bytes"], 96000, inv["msvc"], HZ)
    p = 36
    for note in MIDIS:
        obs = inv["observations"][str(note)]
        age, = struct.unpack_from("<I", blob, p)
        assert 1 < age == obs["age"] < 2400
        controls = blob[p + 4:p + 484]
        assert hashlib.sha256(controls).hexdigest() == obs["evidence"]
        for i, record in enumerate(struct.iter_unpack("<20I", controls)):
            assert record[:3] == (note, obs["strings"], obs["groups"])
            assert bool(record[3]) == (i in (0, 1, 5)) and record[4]
            assert all((word & 0x7f800000) != 0x7f800000 for word in record[5:])
        p += 484
        for j, phase in enumerate(KEY_PHASES):
            yield f"{note}/{phase}", [struct.unpack_from("<QQ", blob, p + 96 * i + 16 * j)
                                     for i in range(64)]
        p += 6144
    assert len(blob) == p + 512 * 16


def describe(seq, factor=1):
    vals = sorted(seq)
    q = [vals[math.ceil(len(vals) * k / 1000) - 1] for k in (950, 990, 999)]
    return [round(x * factor, 3) for x in (mean(vals), median(vals), *q, max(vals))]


def compare(x, y, digits=9):
    if isinstance(x, dict):
        assert x.keys() == y.keys(), (x.keys(), y.keys())
        for k in x:
            compare(x[k], y[k], digits)
    elif isinstance(x, (list, tuple)):
        for a, b in zip(x, y, strict=True):
            compare(a, b, digits)
    else:
        assert abs(x - y) < 10 ** -digits, (x, y)


def contrasts(run, answer):
    pairs = {}
    for pair in PAIRS:
        new, old = pair.split("-")
        before, after = run[old], run[new]
        ab = [before[i][0] < after[i][0] for i in range(8)]
        assert sum(ab) == 4 and all(ab[i] != ab[i + 1] for i in range(0, 8, 2))
        pair_results = pairs[pair] = {}
        for j, unit in enumerate(["us", "cycles"], 1):
            ref = [v[j] for v in before]
            test = [v[j] for v in after]
            ratios = [b / a for a, b in zip(ref, test, strict=True)]
            delta = [100 * (r - 1) for r in ratios]
            result = dict(
                reference=median(ref), candidate=median(test), changes_pct=delta,
                median_pct=median(delta), min_pct=min(delta), max_pct=max(delta),
                faster=sum(d < 0 for d in delta), slower=sum(d > 0 for d in delta),
                equal=delta.count(0), ab_pct=median(d for d, flag in zip(delta, ab) if flag),
                ba_pct=median(d for d, flag in zip(delta, ab) if not flag),
            )
            compare(result, answer[pair][unit], digits=7)
            # Sensitivity only. Each adjacent tour pair contributes one geometric mean.
            geos = [100 * (math.sqrt(ratios[i] * ratios[i + 1]) - 1) for i in range(0, 8, 2)]
            pair_results[unit] = {k: round(v, 6) for k, v in result.items() if k != "changes_pct"}
            pair_results[unit]["four_pairs_pct"] = [round(x, 6) for x in geos]
    return pairs


def phase_at(rate, index):
    # Window boundaries are exact integral block offsets at both sample rates.
    ms_scaled = 64000 * index % (128 * rate)
    if ms_scaled == 0:
        return "initial" if index == 0 else "retrigger"
    if ms_scaled < 64 * rate:
        return "early"
    return "free" if ms_scaled < 96 * rate else "release"


def cost():
    done = check_files(COST)
    guide = read(COST / "order.json")
    assert list(jobs()) == guide["jobs"]
    assert digest(COST / "report.json") == digest(PUB / "precision-cost.json")
    archive = read(COST / "report.json")
    assert archive["end"] == done and guide["provenance"] == archive["method"]
    identity = guide["provenance"]["identity"]
    assert identity["seed"] == 3812
    assert identity["recorder"] == digest(ROOT / "research/benchmarks/free/measure.py")
    assert identity["timing"] == digest(ROOT / "research/benchmarks/free/report.py")
    builds = identity["engine"]
    assert builds == read(COST.parent / "builds.json")
    assert builds["start"] == digest(COST.parent / "start.json")
    for path, expected in builds["scripts"].items():
        base = ROOT / "research" if path.startswith(("benchmarks/", "tools/", "measurements/")) else ROOT
        assert digest(base / path) == expected, path
    for model in MODELS:
        folder = COST.parent / "builds" / model
        manifest = builds["builds"][model]
        assert digest(folder / "build.json") == manifest["manifest"]
        for target in ("capacity", "key_sse2", "key_avx2"):
            assert digest(folder / "obj/Release" / (target + ".exe")) == manifest["binaries"][target]
    proof = COST.parent / "signals"
    assert digest(proof / "passed.json") == guide["provenance"]["signals"]
    assert read(proof / "start.json")["identity"] == identity
    for name, value in read(proof / "passed.json")["files"].items():
        assert digest(proof / name) == value
    marks = read(proof / "observed.json")
    assert len(marks) == 84
    bins, timers, private, cpu = (defaultdict(list) for _ in range(4))
    runs = defaultdict(lambda: defaultdict(list))
    maximum = defaultdict(list)
    counters = {"callbacks": 0, "misses": 0, "ticks": 0}
    log = (COST / "runs.jsonl").read_text(encoding="utf8").splitlines()
    assert len(log) == archive["executions"] == 672
    with (COST / "samples.bin").open("rb") as f:
        for i, (line, job) in enumerate(zip(log, jobs(), strict=True)):
            row = json.loads(line)
            assert row["start"] == f.tell() and row["job"] == job
            blob = f.read(row["size"])
            assert len(blob) == row["size"]
            t, width, rate, n, model = job
            key = f"{width}/{rate}/{n}"
            inv, m = row["invariant"], row["meta"]
            assert inv == marks[f"{width}-{rate}-{n}-{model}"]
            assert inv["width"] == width and inv["hz"] == HZ
            if model in ("V1", "V3", "L1"):
                parent = marks[f"{width}-{rate}-{n}-D{model[1]}"]
                if rate:
                    assert parent == inv
                else:
                    assert parent["observations"] == inv["observations"]
            if rate:
                count = 512 * rate // 64000
                assert inv["input"] == input_hash(rate, n) and inv["frames"] == 64 * count
                assert 0 < inv["peak"] == m["peak"] <= .991 and m["playback"] == [0, 0, 0]
                assert m["backend"] == width and m["hz"] == HZ and m["msvc"] == inv["msvc"]
                assert len(blob) == (count + 1024) * 16
                samples = list(struct.iter_unpack("<QQ", blob[:count * 16]))
                groups = defaultdict(list)
                groups["all"] = samples
                for index, sample in enumerate(samples):
                    groups[phase_at(rate, index)].append(sample)
                assert [len(groups[p]) for p in PHASES] == [1, 3, count//2 - 4, count//4, count//4]
                assert sum(x[0] for x in samples) <= m["loop_ticks"]
                counters["ticks"] += m["loop_ticks"]
                loc = key + "/" + model
                peak = max(range(count), key=lambda j: samples[j][0])
                maximum[loc].append([peak, phase_at(rate, peak), samples[peak][0] / 10])
                private[loc].append(m["done"][2])
                cpu[loc].append(100 * m["cpu100"] / m["loop_ticks"])
                timers[width + "/capacity"].extend(struct.iter_unpack("<QQ", blob[count * 16:]))
            else:
                assert not m
                assert all(inv[k] == v for k, v in archive["layout"][width + "/" + model].items())
                groups = dict(batch(blob, inv))
                timers[width + "/key"].extend(struct.iter_unpack("<QQ", blob[-8192:]))
            for phase, seq in groups.items():
                name = key + "/" + phase
                bins[name + "/" + model].extend(seq)
                records = runs[name][model]
                assert len(records) == t
                stat, size = (mean, 1) if rate else (median, 32)
                ticks, cycles = zip(*seq)
                records.append((i, stat(ticks) / (10 * size), stat(cycles) / size))
        assert not f.read(1)

    windows = {}
    assert bins.keys() == archive["pooled"].keys()
    for name, seq in bins.items():
        rate = int(name.split("/")[1])
        ticks, cycles = zip(*seq)
        if rate:
            late = sum(t * rate > 64 * HZ for t in ticks)
            summary = [len(seq), late, round(100 * late / len(seq), 6),
                       *describe(ticks, .1), *describe(cycles)]
            compare(summary, archive["pooled"][name])
            windows[name] = dict(calls=len(seq), misses=late, min_us=min(ticks) / 10,
                                 mean_us=summary[3], median_us=summary[4], max_us=summary[8])
            if "/all/" in name:
                counters["callbacks"] += len(seq)
                counters["misses"] += late
        else:
            compare(dict(n=len(seq), us=describe(ticks, 1/320), cycles=describe(cycles, 1/32)),
                    archive["pooled"][name])
    for name, seq in timers.items():
        ticks, cycles = zip(*seq)
        compare(dict(n=len(seq), us=describe(ticks, .1), cycles=describe(cycles)), archive["timer"][name])
    for loc in private:
        compare(describe(private[loc]), archive["system"][loc]["private_commit"])
        compare(describe(cpu[loc]), archive["system"][loc]["cpu_pct"])
    assert counters["callbacks"] == archive["events_and_render_calls"] == 331776
    assert counters["misses"] == archive["misses"]
    assert counters["ticks"] / HZ == archive["render_loop_seconds"]
    assert runs.keys() == archive["paired"].keys()
    pairs = {name: contrasts(r, archive["paired"][name]) for name, r in runs.items()}
    transition = {}
    for w in ("sse2", "avx2"):
        for note in MIDIS:
            key = f"{w}/0/0/{note}/"
            for n in MODELS:
                for j, unit in enumerate(["us", "cycles"], 1):
                    diff = [x[j] - y[j] for x, y in zip(runs[key+"transition"][n], runs[key+"next"][n])]
                    label = f"{w}/{note}/{n}/{unit}"
                    values = describe(diff)
                    compare(values, archive["transition_minus_next"][label])
                    transition[label] = dict(median=values[1], increases=sum(v > 0 for v in diff))
    return dict(source=digest(COST / "report.json"), totals=counters, windows=windows,
                worst_per_run=maximum, paired=pairs, transition_minus_next=transition)


def timeout():
    done = check_files(LONG, ".json")
    assert digest(LONG / "summary.json") == digest(PUB / "free-timeout.json")
    a = read(LONG / "summary.json")
    assert a["done"] == done and a["start"] == read(LONG / "start.json")
    plan = a["start"]["plan"]
    assert plan["order"] == ["control", "L1", "V1", "V3"] and plan["limit"] == 150
    assert plan["previous"] == digest(PUB / "precision-timeout.json")
    prior = read(PUB / "precision-timeout.json")
    assert all(prior["results"][k]["status"] == "timeout" for k in ["D1", "D3"])
    assert plan["analyze"] == digest(ROOT / "research/experiments/coupled/timeout.py")
    assert plan["script"] == digest(ROOT / "research/experiments/coupled/free/timeout.py")
    assert plan["protocol"] == digest(ROOT / "docs/rd07/free-timeout-plan.md")
    rows = {}
    earlier = datetime.fromisoformat(a["start"]["time"])
    previous_duration = 0
    inputs = set()
    for model in plan["order"]:
        folder = RD / ("r38h" if model == "control" else "free-check38") / "check" / model
        meta = plan["evidence"]["results"][model]
        assert meta["workers"] == (3 if model == "control" else 2)
        assert digest(folder / "build/Release/atelier.exe") == meta["cli"]["sha256"]
        assert digest(folder / "examples/moonlight-iii.piano") == plan["score"]
        assert digest(folder / "tests/repertoire.py") == plan["test"]
        suite = meta["suite"]
        inputs.add(suite["inputs"])
        assert digest(folder / "tests.xml") == suite["files"]["tests.xml"]
        tests = ET.parse(folder / "tests.xml").findall("testcase")
        assert len(tests) == len({x.get("name") for x in tests}) == 24
        failed = {}
        for case in tests:
            assert case.get("status") in ("run", "fail")
            if case.get("status") == "fail":
                assert case.find("failure") is not None
                failed[case.get("name")] = case.findtext("system-out")
            else:
                assert not any(case.find(k) is not None for k in ("failure", "skipped", "error"))
        assert sorted(failed) == sorted(suite["issues"])
        if model != "control":
            assert failed["hammer"].strip() == "contact force left the root on a hard restrike"
        if model == "L1":
            assert all(s in failed["repertoire"] for s in ("TimeoutExpired", "analyze", "moonlight-iii.piano",
                                                          "timed out after 150 seconds"))
        r = read(LONG / (model + ".json"))
        assert a["results"][model] == r
        started = datetime.fromisoformat(r["started"])
        assert (started - earlier).total_seconds() + 1 >= previous_duration
        earlier, previous_duration = started, r["seconds"]
        if model == "L1":
            assert r["status"] == "timeout" and r["code"] is None and r["seconds"] >= 150
            assert model not in a["checks"]
        else:
            assert r["status"] == "finished" and r["code"] == 0 and 0 < r["seconds"] < 150
            assert r["notes"] == 6532 and r["frames"] == 20664219 and r["checks"]
            assert r["limited"] == 0 and r["peak"] < 0 and -60 < r["rms"] < -6
            assert r["stdout"]["bytes"] > 0 and r["stderr"]["bytes"] == 0
            assert a["checks"][model]["length"] and a["checks"][model]["signal"]
            if model == "control":
                assert prior["results"]["control"]["stdout"] == r["stdout"]
                assert prior["start"]["plan"]["details"]["control"]["exe"] == meta["cli"]
        rows[model] = dict(failed=sorted(failed), passed=24-len(failed),
                           status=r["status"], observed_seconds=r["seconds"],
                           completion_seconds=r["seconds"] if r["status"] == "finished" else None)
    assert len(inputs) == 1
    assert (datetime.fromisoformat(done["time"]) - earlier).total_seconds() + 1 >= previous_duration
    return dict(source=digest(LONG / "summary.json"), records=rows)


if __name__ == "__main__":
    if not __debug__ or sys.argv[1:] not in ([], ["--export"]):
        raise SystemExit("Use Python without -O. Optional argument: --export")
    result = {"R38l": cost(), "R38m": timeout()}
    data = json.dumps(result, sort_keys=True, allow_nan=False, indent=1).encode("utf8") + b"\n"
    if sys.argv[1:]:
        OUT.parent.mkdir(exist_ok=True)
        with OUT.open("xb") as file:
            file.write(data)
    if OUT.exists():
        assert data == OUT.read_bytes(), "Audit output differs"
    print(result["R38l"]["totals"], result["R38m"]["records"])
    print("Audit SHA-256", hashlib.sha256(data).hexdigest())
