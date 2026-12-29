"""Summarize A03 pairs with the original R39q rules and an unrounded integer cross-check."""

from __future__ import annotations

from collections import defaultdict
from fractions import Fraction
from statistics import median

import capacity_pairs as capture
import locations

q = capture.q
require = capture.require
COLUMNS = ("ticks", "cycles")
BANDS = ("first", "strike", "post1", "post2", "post3", "post4", "post5_15", "release", "other")


def raw_metrics(case, data, cold):
    if cold:
        return {"first": list(data[0])}
    warm = (case.rate * 3 + 10 * case.block - 1) // (10 * case.block)
    times, cycles = zip(*data[warm:])
    return {"mean": [sum(times), sum(cycles)], "p99": [q.stats.rank(sorted(t), 99) for t in (times, cycles)]}


def ratios(records):
    # The two launches share a clock, a phase and counts. A ratio of sums equals
    # the ratio of means even when neither arithmetic mean is an integer.
    result = {}
    for metric in records[0][1]:
        for j, column in enumerate(COLUMNS):
            values = [
                (first, 100 * (Fraction(other[metric][j], ref[metric][j]) - 1)) for first, ref, other in records
            ]
            delta = [v for _, v in values]
            ab = median([v for first, v in values if first])
            ba = median([v for first, v in values if not first])
            result[metric + "_" + column] = {
                "median": median(delta),
                "baseline_first": ab,
                "other_first": ba,
                "reversal": min(ab, ba) < 0 < max(ab, ba),
                "down": sum(x < 0 for x in delta),
                "paired": delta,
            }
    return result


def exact(records, cold):
    raw = ratios(records)

    def both(metric, limit):
        return all(raw[metric + "_" + column]["median"] > limit for column in COLUMNS)

    return raw, {"mean": both("first" if cold else "mean", 3), "p99": not cold and both("p99", 10)}


def window_detail(case, markers, hz, a, b):
    roles, edges = markers
    totals = locations.cross(case, hz, roles, edges, a, b)
    folded = locations.collapse(totals)
    require(set(folded) == set(BANDS) and sum(folded["post1"][:4]) == 120, "Unexpected repetition count")
    summary = {}
    means = ({}, {})
    for side, samples in enumerate((a, b)):
        group = defaultdict(list)
        for role, point in zip(roles, samples, strict=True):
            group[role].append(point)
        for role, points in group.items():
            stats = q.stats.group(points, case, hz)
            require(stats[1] == folded[role][side + 1] + folded[role][3], "Location accounting")
            summary.setdefault(role, []).append(stats)
            means[side][role] = [sum(column) for column in zip(*points)]
    return {"by_edge": totals, "windows": summary}, means


def numeric(x):
    if isinstance(x, Fraction):
        return float(x)
    if isinstance(x, dict):
        return {k: numeric(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [numeric(v) for v in x]
    return x


def summarize(items):
    cases = defaultdict(list)
    waveform = {}
    setup = {}
    rate = None
    for job, case, pcm, left, right in items:
        name, backend, alt = job["case"], job["backend"], job["other"]
        require(waveform.setdefault((name, backend), pcm) == pcm, "Different PCM")
        first = job["order"][0] == capture.BASE
        stream = q.events(name, case)
        a, b = (q.describe(name, case, stream, *pair) for pair in (left, right))
        hz = left[0]["hz"]
        stamp = (hz, left[0]["msvc"])
        rate = rate or stamp
        require(stamp == rate and right[0]["hz"] == hz and right[0]["msvc"] == stamp[1], "Clock mismatch")
        row = {"base": a, "other": b, "base_first": first}
        raw = [raw_metrics(case, samples, name == "cold") for _, samples in (left, right)]
        if case.mode == "repeat":
            if name not in setup:
                setup[name] = locations.classify(case, stream)
            row["details"], segments = window_detail(case, setup[name], hz, left[1], right[1])
            for d, m in zip(raw, segments, strict=True):
                d.update(m)
        cases[name, backend, alt].append((row, raw))
    output = []
    qualified = {}
    for (name, backend, alt), pairs in sorted(cases.items()):
        legacy = [(r["base"], r["other"], r["base_first"]) for r, _ in pairs]
        require(sum(yes for _, _, yes in legacy) * 2 == len(pairs), "Unbalanced sequence")
        old = q.summarize(name, legacy)
        differences, flags = exact([(r["base_first"], *raw) for r, raw in pairs], name == "cold")
        holds = {k for k, status in old["flags"].items() if status} | {k for k, bad in flags.items() if bad}
        record = {
            "name": name,
            "backend": backend,
            "other": alt,
            "digest": waveform[name, backend],
            "historical": old,
            "raw": differences,
            "clock_alerts": flags,
            "review": sorted(holds),
            "trials": [r for r, _ in pairs],
        }
        if "details" in pairs[0][0]:
            matrix = locations.pooled([r["details"]["by_edge"] for r, _ in pairs])
            require(locations.account(matrix) == old["misses"], "Different deadlines")
            record.update(total=locations.collapse(matrix), edges=matrix)
        output.append(record)
        if name == "cold" or name.startswith("repeat"):
            key = "first" if name == "cold" else "post1"
            qualified.setdefault((name, backend), {})[alt] = [
                differences[key + "_" + unit]["median"] for unit in COLUMNS
            ]
    primary = []
    for (name, backend), pair in sorted(qualified.items()):
        gains, noise = pair[capture.OTHER], pair[capture.SAME]
        primary.append(
            {
                "name": name,
                "backend": backend,
                "change": gains,
                "self_change": noise,
                "supports": all(d < 0 and d < s for d, s in zip(gains, noise, strict=True)),
            }
        )
    require(rate is not None, "No observations")
    return numeric(
        dict(hz=rate[0], msvc=rate[1], crossings=locations.TOTALS, primary=primary, cases=output, **q.header())
    )
