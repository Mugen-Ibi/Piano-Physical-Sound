"""Corresponding first-buffer comparisons, with exact decisions on raw integer clocks."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import tempfile
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median

import prepare

ledger, fb, original = prepare.ledger, prepare.fb, prepare.original
require = prepare.require
ARMS = (*prepare.MODELS[1:], "self")
SEED, PAIRS, COUNT = 4115, 8, 7
FIELDS = ("cycles", "ticks", "transition_cycles", "tail_cycles")


def schedule():
    rng = random.Random(SEED)
    jobs = []
    for case in fb.cases():
        for arm in ARMS:
            for i, order in enumerate(fb.order(("base", arm), PAIRS, rng)):
                jobs.append([list(case), arm, i, list(order)])
    require(len(jobs) == 720, "Changed design")
    rng.shuffle(jobs)
    return jobs


def participants(root):
    pcm, build = prepare.proof(root)
    exes = {k: v["programs"]["full"] for k, v in build["binaries"].items()}
    exes["self"] = exes["base"]
    return pcm, {
        "id": "R41e",
        "seed": SEED,
        "pairs": PAIRS,
        "count": COUNT,
        "shifts": [[1152, 4992], [4992, 6144]],
        "revision": prepare.SOURCE,
        "checks": ledger.digest(root / "proof.json"),
        "models": ledger.digest(root / "builds.json"),
        "script": ledger.digest(__file__),
        "plan": ledger.digest(prepare.PLAN),
        "programs": exes,
    }


def subject(name):
    return "base" if name == "self" else name


def record(root, out):
    pcm, design = participants(root)
    jobs = schedule()
    out.mkdir(parents=True)
    ledger.write_new(
        out / "start.json",
        {"design": design, "jobs": jobs, "system": ledger.environment(), "started": ledger.timestamp()},
    )
    hz = None
    with (
        (out / "runs.jsonl").open("x", encoding="utf8", newline="\n") as f,
        tempfile.TemporaryDirectory(dir=out) as scratch,
    ):
        raw, tape = Path(scratch) / "result.f32", Path(scratch) / "tape.bin"
        for i, (case, _, _, order) in enumerate(jobs):
            for arm in order:
                exe = fb.exe(root / subject(arm), "full")
                stamp = ledger.digest(exe)
                require(stamp == design["programs"][arm], "Executable changed")
                with raw.open("wb"):
                    pass
                data = subprocess.check_output([exe, *map(str, case), str(COUNT), "0", raw, tape], timeout=120)
                freq, row = original.inspect(data, COUNT)
                if hz is None:
                    hz = freq
                require(
                    freq == hz and ledger.digest(exe) == stamp and ledger.digest(raw) == pcm[tuple(case)],
                    "Wrong rate, executable or signal",
                )
                log = {"id": i, "arm": arm, "exe": stamp, "hz": hz, "sha": pcm[tuple(case)], "raw": row}
                f.write(json.dumps(log, separators=(",", ":")) + "\n")
                f.flush()
            if (i + 1) % 24 == 0:
                print(ledger.timestamp(), i + 1, len(jobs), flush=True)
    require(participants(root) == (pcm, design), "Build or reference changed")
    ledger.write_new(
        out / "end.json",
        {
            "finished": ledger.timestamp(),
            "plan": ledger.digest(out / "start.json"),
            "runs": ledger.digest(out / "runs.jsonl"),
            "hz": hz,
        },
    )


def observed(root, out):
    pcm, design = participants(root)
    jobs = schedule()
    start = prepare.read(out / "start.json")
    done = prepare.read(out / "end.json")
    require(
        start["design"] == design
        and start["jobs"] == jobs
        and done["plan"] == ledger.digest(out / "start.json")
        and done["runs"] == ledger.digest(out / "runs.jsonl")
        and type(done["hz"]) is int
        and done["hz"] > 0,
        "Changed timing session",
    )
    groups = defaultdict(list)
    with (out / "runs.jsonl").open("r", encoding="utf8") as stream:
        for i, (case, arm, number, order) in enumerate(jobs):
            pair = {}
            for label in order:
                sample = json.loads(stream.readline())
                require(
                    sample["id"] == i
                    and sample["arm"] == label
                    and sample["exe"] == design["programs"][label]
                    and sample["hz"] == done["hz"]
                    and sample["sha"] == pcm[tuple(case)],
                    "Unexpected sample",
                )
                require(len(sample["raw"]) == COUNT, "Incomplete launch")
                for row in sample["raw"]:
                    require(
                        len(row) == 2 * len(fb.METRICS)
                        and all(type(x) is int and x >= 0 for x in row)
                        and min(original.metrics(row).values()) > 0,
                        "Invalid clock",
                    )
                pair[label] = sample
            groups[tuple(case), arm].append((number, order[0] == "base", pair["base"], pair[arm]))
        require(not stream.read(1), "Unexpected trailing launch")
    expected = {(case, arm) for case in fb.cases() for arm in ARMS}
    require(set(groups) == expected, "Missing pairs")
    return groups, {k: start[k] for k in ("design", "system", "started")}, done


def launch(row):
    require(len(row["raw"]) == COUNT, "Unexpected call count")
    metrics = [original.metrics(x) for x in row["raw"][1:]]
    return {k: median([Fraction(r[k]) for r in metrics]) for k in FIELDS}


def differences(sequence):
    require(len(sequence) == PAIRS and sum(first for first, _ in sequence) == PAIRS // 2, "Unbalanced order")
    values = [ratio for _, ratio in sequence]
    ab = median([v for first, v in sequence if first])
    ba = median([v for first, v in sequence if not first])
    return {
        "median": median(values),
        "base_first": ab,
        "candidate_first": ba,
        "min": min(values),
        "max": max(values),
        "shorter": sum(v < 0 for v in values),
        "equal": values.count(0),
        "order_flip": min(ab, ba) < 0 < max(ab, ba),
        "ratios_pct": values,
    }


def contrast(case, arm, pairs):
    require(len(pairs) == PAIRS and {p[0] for p in pairs} == set(range(PAIRS)), "Pair coverage")
    ordered = sorted(pairs)
    changes = defaultdict(list)
    for _, first, baseline, candidate in ordered:
        a, b = launch(baseline), launch(candidate)
        for k in FIELDS:
            changes[k].append((first, 100 * (b[k] / a[k] - 1)))
    base, other = [original.stats([p[i] for p in ordered], case[1]) for i in (2, 3)]
    diff = [b - a for a, b in zip(base["by_run"], other["by_run"], strict=True)]
    return {
        "case": list(case),
        "arm": arm,
        "changes": {k: differences(items) for k, items in changes.items()},
        "baseline": base,
        "candidate": other,
        "late_diff": diff,
        "warning": sum(x > 0 for x in diff) > PAIRS // 2 and sum(diff) > 0,
    }


def filter_arm(rows, reference):
    main = [r for r in rows if r["case"][2] < 2]
    require(
        len(main) == 12 and len(rows) == 18 and {tuple(r["case"]) for r in rows} == set(fb.cases()), "Case grid"
    )
    cycles = [r["changes"]["cycles"]["median"] for r in main]
    med = median(cycles)
    count = sum(v < 0 for v in cycles)
    worst = {k: max(r["changes"][k]["median"] for r in rows) for k in FIELDS if k != "ticks"}
    return {
        "main_median": med,
        "improved": count,
        "worst": worst,
        "screen": count >= 10 and med <= -2 and med < reference and max(worst.values()) <= 3,
        "warnings": [r["case"] for r in rows if r["warning"]],
        "time_over3": [r["case"] for r in rows if r["changes"]["ticks"]["median"] > 3],
        "order_reversals": [r["case"] for r in rows if r["changes"]["cycles"]["order_flip"]],
        "windows": {
            k: rollup(subset)
            for k, subset in (
                ("main", main),
                ("first", [r for r in main if r["case"][2] == 0]),
                ("repeat", [r for r in main if r["case"][2] == 1]),
                ("shift", [r for r in rows if r["case"][2] == 2]),
            )
        },
    }


def rollup(rows):
    return {
        "cycles": median([r["changes"]["cycles"]["median"] for r in rows]),
        "time": median([r["changes"]["ticks"]["median"] for r in rows]),
        "base_first": median([r["changes"]["cycles"]["base_first"] for r in rows]),
        "candidate_first": median([r["changes"]["cycles"]["candidate_first"] for r in rows]),
        "calls": sum(r["baseline"]["calls"] for r in rows),
        "base_misses": sum(r["baseline"]["late"] for r in rows),
        "other_misses": sum(r["candidate"]["late"] for r in rows),
    }


def render_json(x):
    if isinstance(x, Fraction):
        return float(x)
    if isinstance(x, dict):
        return {k: render_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [render_json(v) for v in x]
    return x


def analyze(root, out):
    groups, start, end = observed(root, out)
    all_rows = {k: [contrast(c, k, groups[c, k]) for c in fb.cases()] for k in ARMS}
    ref = rollup([row for row in all_rows["self"] if row["case"][2] < 2])["cycles"]
    gates = {k: filter_arm(rows, ref) for k, rows in all_rows.items()}
    return render_json(
        {
            "start": start,
            "end": end,
            "pairs": sum(len(v) for v in groups.values()),
            "arms": gates,
            "cases": all_rows,
        }
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "replay", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    if args.action == "record":
        require(args.exclusive, "Dedicated measurement required")
        record(args.root.resolve(), args.out.resolve())
    else:
        report = analyze(args.root.resolve(), args.out.resolve())
        path = args.out / "report.json"
        if args.action == "verify":
            require(prepare.read(path) == report, "Report changed")
        else:
            ledger.write_new(path, report)
        print(report["pairs"], ledger.digest(path))
