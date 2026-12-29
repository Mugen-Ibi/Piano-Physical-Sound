"""Reconstruct A10j paired timing results and warning screens from the binary records."""

import argparse
import hashlib
import json
import random
from fractions import Fraction
from itertools import pairwise, permutations
from pathlib import Path
from statistics import median

import numpy as np
import prepare as plan
from prepare import ledger, old_report, read, require

PAIRS = (("P", "E"), ("D0", "T0"), ("D1", "T1"), ("D0", "D1"), ("T0", "T1"), ("P", "D0"), ("E", "T0"))
SLOTS = (
    (0, 1, 5, 2, 4, 3),
    (1, 2, 0, 3, 5, 4),
    (2, 3, 1, 4, 0, 5),
    (3, 4, 2, 5, 1, 0),
    (4, 5, 3, 0, 2, 1),
    (5, 0, 4, 1, 3, 2),
)
SAMPLE = np.dtype([("ticks", "<u8"), ("cycles", "<u8"), ("cpu", "<u4"), ("events", "<u4")])


def planned(rows, mode):
    for i in range(6):
        require(sorted(s[i] for s in SLOTS) == list(range(6)), "Unbalanced orders")
    require(
        sorted((a, b) for s in SLOTS for a, b in pairwise(s)) == list(permutations(range(6), 2)),
        "Unbalanced pairs",
    )
    if mode == "preflight":
        data = [g for g in rows if g["case"] in plan.SMOKE and (g["hz"], g["n"], g["phase"]) == (48000, 127, 3)]
        require(len(data) == 26, "Preflight count")
        return data
    data = list(rows)
    random.Random(10107).shuffle(data)
    return data


def decode(i, parent, spec, metadata, stream, rounds):
    n = spec["calls"]
    counts = np.bincount([e[0] // spec["n"] for e in spec["ev"]], minlength=n)
    values = {v: np.empty((rounds, n, 3), dtype=np.int64) for v in plan.TAGS}
    direct = []
    hashes = set()
    for r in range(rounds):
        order = [plan.TAGS[j] for j in SLOTS[(i + r) % 6]]
        direct.append(order)
        for v in order:
            row = json.loads(next(metadata))
            require(
                (row["rep"], row["parent"], row["v"], row["case"]) == (r, parent, v, spec["id"])
                and row["position"] == stream.tell(),
                "Order or position",
            )
            hashes.add(row["sha"])
            block = stream.read(n * SAMPLE.itemsize)
            require(
                len(block) == n * 24 and hashlib.sha256(block).hexdigest() == row["ticks_hash"],
                "Truncated record",
            )
            data = np.frombuffer(block, dtype=SAMPLE)
            require(
                (data["ticks"] > 0).all()
                and (data["cycles"] > 0).all()
                and (data["cpu"] == 2).all()
                and np.array_equal(data["events"], counts),
                "Bad captured event, CPU or clock",
            )
            values[v][r] = np.column_stack([data["ticks"], data["cycles"], counts])
    require(len(hashes) == 1 and len(next(iter(hashes))) == 64, "Divergent output")
    return values, direct, counts, hashes.pop()


def windows(spec, counts):
    parts = {"all": counts >= 0, "event": counts > 0, "plain": counts == 0}
    if spec["case"] in plan.SMOKE[4:]:
        i = np.arange(len(counts))
        require(np.array_equal(np.flatnonzero(counts), [128]), "Missing entry")
        parts.update(pre=i < 128, strike=i == 128, following=(i >= 129) & (i < 133), held=i >= 133)
    return {k: m for k, m in parts.items() if m.any()}


def ranks(samples):
    """Twice the median and the inverted-CDF p99 in raw integer units."""

    def pick(items):
        count = len(items)
        lo, hi, end = (count - 1) // 2, count // 2, (99 * count - 1) // 100
        values = np.partition(items, [lo, hi, end])
        return int(values[lo]) + int(values[hi]), int(values[end])

    return [
        (pick(series.ravel()), [pick(row) for row in series]) for series in (samples[:, :, 0], samples[:, :, 1])
    ]


def thresholds(a, b):
    """Use the strict registered inequalities, independent of display rounding."""
    (am, ap), before = a
    (bm, bp), after = b
    pairs = list(zip(before, after, strict=True))
    ratio = median(Fraction(v[0], u[0]) for u, v in pairs)
    return {
        "decision": {"median": 20 * bm > 21 * am, "p99": 10 * bp > 11 * ap},
        "rounds": {
            "improved": sum(20 * v[0] < 19 * u[0] for u, v in pairs),
            "worse_median": sum(20 * v[0] > 21 * u[0] for u, v in pairs),
            "worse_p99": sum(10 * v[1] > 11 * u[1] for u, v in pairs),
            "below_minus_five": ratio < Fraction(19, 20),
        },
    }


def compare(ref, candidate, steps, ms, order, raw):
    test = old_report.compare(steps[ref], steps[candidate])
    for j, unit in enumerate(("us", "cycles")):
        exact = thresholds(raw[ref][j], raw[candidate][j])
        test[unit].update(exact["rounds"])
        if j == 0:
            test["flags"].update(exact["decision"])
    a, b = ms[ref], ms[candidate]
    before = [o.index(candidate) < o.index(ref) for o in order]
    added = (~a & b).sum(axis=1)
    removed = (a & ~b).sum(axis=1)
    require(test["deltas"] == (added - removed).tolist(), "Unmatched misses")
    test.update(
        added=added.tolist(), removed=removed.tolist(), candidate_first=before, common=int((a & b).sum())
    )
    return test


def analyze(spec, data, order, counts, hz):
    result = {}
    for k, m in windows(spec, counts).items():
        subset = {v: x[:, m] for v, x in data.items()}
        values = {v: old_report.summarize(x, spec, hz) for v, x in subset.items()}
        misses = {v: x[:, :, 0] * spec["hz"] > hz * spec["n"] for v, x in subset.items()}
        raw = {v: ranks(x) for v, x in subset.items()}
        pairs = {
            ref + "-" + candidate: compare(ref, candidate, values, misses, order, raw)
            for ref, candidate in PAIRS
        }
        result[k] = {"sections": values, "pairs": pairs}
    return result


def flags(record):
    bad = {"misses": record["increased"], "p50": record["us"]["worse_median"], "p99": record["us"]["worse_p99"]}
    return [k for k, n in bad.items() if n >= 2]


def combined(entries):
    misses = np.array([r["misses"] for r in entries])
    increments = np.array([r["deltas"] for r in entries])
    before = np.array([r["candidate_first"] for r in entries])
    extra = np.array([r["added"] for r in entries])
    removed = np.array([r["removed"] for r in entries])
    total = misses.sum(axis=0).tolist()
    both = sum(r["common"] for r in entries)
    require(
        [both + int(y.sum()) for y in (removed, extra)] == total and increments.sum() == total[1] - total[0],
        "Unmatched aggregates",
    )
    return {
        "conditions": len(entries),
        "calls": sum(r["calls"] for r in entries),
        "misses": total,
        "additional": int(extra.sum()),
        "resolved": int(removed.sum()),
        "both": both,
        "rounds": increments.sum(axis=0).tolist(),
        "candidate_first": int(increments[before].sum()),
        "ref_first": int(increments[~before].sum()),
        "candidate_first_trials": int(before.sum()),
        "ref_first_trials": int((~before).sum()),
        "alarms": sum(any(r["flags"].values()) for r in entries),
        "repeated": sum(bool(flags(r)) for r in entries),
        "p50_change_medians": {
            k: round(float(np.median([r[k]["paired"][1] for r in entries])), 6) for k in ("cycles", "us")
        },
    }


def summarize(profile):
    primary = {}
    collection = {k: v["all"] for k, v in profile.items()}
    for case in old_report.PRIMARIES:
        for width in ("1", "2"):
            rows = [row for k, row in collection.items() if k.split("-")[1] == width and k.endswith("-" + case)]
            require(len(rows) == 8, "Wrong number of conditions")
            passed = sum(all(r[u]["below_minus_five"] for u in ("cycles", "us")) for r in rows)
            primary[case + "-" + width] = {"passed": passed, **combined(rows)}
    result = {
        "primary": primary,
        "passed_speed": all(t["passed"] >= 6 for t in primary.values()),
        "all": combined(list(collection.values())),
        "prestruck": combined([v for k, v in collection.items() if k.split("-")[-1] in plan.ACTIVE]),
        "original": combined([v for k, v in collection.items() if k.split("-")[-1] not in plan.SMOKE[5:]]),
    }
    for part in ("all", "strike", "following"):
        items = {k: j[part] for k, j in profile.items() if part in j}
        result[part + "_repeated"] = {k: flags(v) for k, v in items.items() if flags(v)}
        result[part + "_alerts"] = {
            k: [t for t, a in v["flags"].items() if a] for k, v in items.items() if any(v["flags"].values())
        }
        if part != "all":
            result[part] = {
                case: combined([r for k, r in items.items() if k.endswith("-" + case)])
                for case in plan.SMOKE[4:]
            }
    return result


def decision(profiles):
    stats = {k: summarize(q) for k, q in profiles.items()}
    alerts = {}
    for part in ("all", "strike", "following"):
        affected = set().union(*(row[part + "_repeated"] for row in stats.values()))
        noise = set().union(*(stats[k][part + "_repeated"] for k in ("D0-D1", "T0-T1")))
        headline = set(stats["P-E"][part + "_repeated"])
        alerts[part] = {
            "any": len(affected),
            "normal": len(headline),
            "self": len(noise),
            "both": sorted(noise & headline),
            "normal_only": sorted(headline - noise),
        }
    return {
        "comparisons": stats,
        "recurring": alerts,
        "primary_passed": all(stats[k]["passed_speed"] for k in ("P-E", "D0-T0", "D1-T1")),
        "hold_for_recurrence": any(group["any"] for group in alerts.values()),
    }


def trace(rows, stage, mode, destination, verify):
    source = stage / mode
    info, done = [read(source / (key + ".json")) for key in ("start", "done")]
    require(
        info["lock"] == done["lock"] == ledger.digest(stage / "lock.json")
        and info["mode"] == mode
        and info["cpu"] == 2
        and info["qpc"] > 0
        and done["inputs"] == ledger.digest(stage / "inputs.json"),
        "Different lock or capture",
    )
    specs = planned(rows, mode)
    require(done["groups"] == len(specs), "Incomplete recording")
    blank = np.fromfile(source / "empty.bin", dtype=SAMPLE)
    require(len(blank) == 4096 and (blank["cpu"] == 2).all() and not blank["events"].any(), "Empty call")
    trial_count = call_count = 0
    profiles = {p: {a + "-" + b: {} for a, b in PAIRS} for p in plan.PARENTS}
    locked = {}
    rounds = 1 if mode == "preflight" else 6
    with (source / "calls.bin").open("rb") as stream, (source / "runs.jsonl").open(encoding="utf8") as meta:
        for i, spec in enumerate(specs):
            for parent in plan.PARENTS if i % 2 == 0 else plan.PARENTS[::-1]:
                data, order, counts, pcm = decode(i, parent, spec, meta, stream, rounds)
                key = parent + "-" + spec["id"]
                locked[key] = pcm
                trial_count += rounds * 6
                call_count += rounds * 6 * spec["calls"]
                if mode == "formal":
                    sections = analyze(spec, data, order, counts, info["qpc"])
                    report = {
                        "case": spec["id"],
                        "parent": parent,
                        "order": order,
                        "pcm": pcm,
                        "sections": sections,
                    }
                    target = destination / (key + ".json")
                    if not verify:
                        ledger.write_new(target, report)
                    require(report == read(target), "Different detail")
                    for pair, records in profiles[parent].items():
                        records[spec["id"]] = {k: s["pairs"][pair] for k, s in sections.items()}
        require(not stream.read(1) and not meta.read(1), "Extra raw data")
    require(len(locked) == 2 * len(specs) and trial_count == (24192 if mode == "formal" else 312), "Coverage")
    return {
        "pcm": locked,
        "calls": call_count,
        "trials": trial_count,
        "start": info,
        "end": done,
        "overhead": {k: old_report.stats(blank[k]).tolist() for k in ("ticks", "cycles")},
        "parents": {k: decision(v) for k, v in profiles.items()} if mode == "formal" else {},
    }


def replay(root, stage, dest, verify):
    rows = plan.audit(root, stage)
    start, done = [read(stage / f"{name}.json") for name in ("start", "done")]
    require(
        start["lock"] == ledger.digest(stage / "lock.json")
        and done["start"] == ledger.digest(stage / "start.json"),
        "Invalid start",
    )
    require(done["files"] == {m: plan.evidence(stage, m) for m in plan.MODES}, "Changed evidence")
    details = dest / "details"
    if not verify:
        details.mkdir(parents=True)
    summaries = {m: trace(rows, stage, m, details, verify) for m in plan.MODES}
    for k, digest in summaries["preflight"]["pcm"].items():
        require(summaries["formal"]["pcm"][k] == digest, "Changed PCM after preflight")
    files = {p.name: ledger.digest(p) for p in details.iterdir()}
    require(len(files) == 672, "Missing per-input report")
    combined = {
        "id": "A10j",
        "lock": read(stage / "lock.json"),
        "start": start,
        "done": done,
        "details": files,
        "analysis": summaries,
        "metrics": list(old_report.QUALIFIERS),
    }
    path = dest / "summary.json"
    if not verify:
        ledger.write_new(path, combined)
    require(combined == read(path), "Different summary")
    print(ledger.digest(path), summaries["formal"]["calls"])
    for parent, status in summaries["formal"]["parents"].items():
        print(
            parent, status["primary_passed"], status["hold_for_recurrence"], status["comparisons"]["P-E"]["all"]
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", type=Path)
    p.add_argument("dest", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    replay(args.root, args.stage, args.dest, args.verify)
