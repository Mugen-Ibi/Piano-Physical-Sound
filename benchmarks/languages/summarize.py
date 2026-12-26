"""Audit the raw A02 timings and write a compact, column-labelled JSON report."""
import argparse
import json
import math
import re
from array import array
from collections import defaultdict
from itertools import chain
from pathlib import Path
from statistics import median

from build import sha, sources
from plan import BASE, BUILD_REPS, CASES, GATE, GROUPS, KERNELS, REPS
from run import schedule


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def quantile(sorted_data, per_thousand):
    # Nearest rank, defined also for the last sample.
    return sorted_data[(len(sorted_data) * per_thousand - 1) // 1000]


def compact(items):
    return [round(v, 6) if type(v) is float else v for v in items]


def check_files(work, pilot):
    out = work / ("pilot" if pilot else "timed")
    build, checks = read(work / "build.json"), read(work / "validation.json")
    meta = read(out / "meta.json")
    if meta["pilot"] != pilot or checks["gate"] != GATE or meta["sources"] != sources():
        raise ValueError("Experiment/source mismatch")
    if not pilot and len(build["build_ms"]["receiver-native"]) != BUILD_REPS:
        raise ValueError("Incomplete build timing")
    for file, digest in meta["raw_sha256"].items():
        if sha(out / file) != digest:
            raise ValueError("Raw data mismatch")
    expected = [(i, name, label) for i, name, order in schedule() if not pilot or i == 0 for label in order]
    rows = defaultdict(lambda: defaultdict(list))
    with (out / "runs.ndjson").open(encoding="utf-8") as runs, (out / "ticks.bin").open("rb") as ticks:
        for line, item in zip(runs, expected, strict=True):
            row = json.loads(line)
            name, variant = row["case"], row["variant"]
            reference = checks["cases"][name]
            if (row["round"], name, variant) != item or row["new"] or \
                    row["sha256"] != reference["sha256"] or row["floats"] != reference["floats"]:
                raise ValueError("Order, allocation or verification failure")
            data = array("Q")
            data.fromfile(ticks, CASES[name][-1])
            if sum(data) > row["loop_ticks"] or row["frequency"] <= 0:
                raise ValueError("Invalid loop timing")
            row["data"] = data
            row["elapsed"] = sum(data) / row["frequency"]
            rows[name][variant].append(row)
        if ticks.read(1) or len(expected) != meta["runs"]:
            raise ValueError("Unexpected trailing data")
    return build, checks, meta, rows


COLUMNS = [
    "blocks", "mean_us", "p50_us", "p95_us", "p99_us", "p999_us", "max_us", "first_median_us",
    "misses", "miss_fraction", "loop_cycles_per_block", "thread_pct_audio", "thread_pct_loop",
    "ws_before_median_MiB", "ws_after_median_MiB", "peak_ws_max_MiB", "private_after_max_MiB",
    "algorithmic_GB_s", "new_calls", "qpc_pair_median_us", "loop_ms", "cpu_ms",
    "qpc_pair_mean_us", "qpc_pair_p99_median_us", "qpc_tick_us",
]
PAIR_COLUMNS = ["time_q25", "time_median", "time_q75", "cycles_median", "p99_ratio",
                "paired_20pct_wins", "rounds", "passes_case"]


def metrics(rows, case, trace):
    _, rate, n, _, _, blocks = case
    freq, = {row["frequency"] for row in rows}
    data = sorted(chain.from_iterable(r["data"] for r in rows))
    total = len(data)
    wall = sum(r["loop_ticks"] for r in rows) / freq
    cpu = sum(r["cpu_100ns"] for r in rows) * 1e-7
    misses = sum(t * rate > freq * n for t in data)
    scale = 1e6 / freq
    mib = 1024 * 1024
    cycles = sum(r["cycles"] for r in rows)
    duration = sum(data) / freq
    return [
        total, duration * 1e6 / total, *(quantile(data, k) * scale for k in (500, 950, 990, 999)),
        data[-1] * scale, median(r["data"][0] for r in rows) * scale, misses, misses / total,
        cycles / total, 100 * cpu / (total * n / rate), 100 * cpu / wall,
        median(r["initial_ws"] for r in rows) / mib, median(r["final_ws"] for r in rows) / mib,
        max(r["peak_ws"] for r in rows) / mib, max(r["private"] for r in rows) / mib,
        trace["buffer_bytes"] * len(rows) / duration / 1e9, sum(r["new"] for r in rows),
        median(r["qpc_pair_ticks"] for r in rows) * scale, wall * 1e3, cpu * 1e3,
        sum(r["qpc_total_ticks"] for r in rows) * scale / (len(rows) * 1024),
        median(r["qpc_p99_ticks"] for r in rows) * scale, scale,
    ]


def pair(a, b, stats_a, stats_b):
    ratios = [x["elapsed"] / y["elapsed"] for x, y in zip(a, b, strict=True)]
    cycles = [x["cycles"] / y["cycles"] for x, y in zip(a, b, strict=True)]
    wins = sum(t <= GATE["mean_time_ratio_at_most"] and c <= GATE["mean_cycles_ratio_at_most"]
               for t, c in zip(ratios, cycles))
    tail = stats_a[COLUMNS.index("p99_us")] / stats_b[COLUMNS.index("p99_us")]
    extra = stats_a[COLUMNS.index("misses")] - stats_b[COLUMNS.index("misses")]
    passed = wins >= math.ceil(len(a) * GATE["paired_success_fraction_at_least"]) and \
        tail <= GATE["pooled_p99_ratio_at_most"] and extra <= GATE["more_misses_allowed"]
    ratios.sort()
    return compact([quantile(ratios, 250), median(ratios), quantile(ratios, 750), median(cycles),
                    tail, wins, len(a), passed])


def controls(label):
    if label in {"A0-cl", "repeat"}:
        return ["A0"]
    scope = label.split("/")[0]
    return [v for v in ("A0", scope + "/ms-cpp", scope + "/cl-cpp") if v != label]


def report(work, pilot):
    build, checks, meta, rows = check_files(work, pilot)
    # Strip local installation paths and repeated source hashes.
    build.pop("sources")
    build["host"]["clang"] = build["host"]["clang"].splitlines()[0]
    build["host"]["msvc"] = next(line for line in build["host"]["msvc"].splitlines() if "Version" in line)
    cases, timed_floats = {}, 0
    for name, case in CASES.items():
        mode, rate, n, voices, style, blocks = case
        observed = rows[name]
        check = checks["cases"][name]
        trace = check["trace"]
        reps = 1 if pilot else REPS[mode]
        if any(len(observed[label]) != reps for label in GROUPS[mode]):
            raise ValueError("Incomplete repetitions")
        timed_floats += check["floats"] * reps * len(observed)
        stats = {v: metrics(observed[v], case, trace) for v in GROUPS[mode]}
        comparisons = {v: {ref: pair(observed[v], observed[ref], stats[v], stats[ref])
                           for ref in controls(v)} for v in GROUPS[mode] if v != "A0"}
        cases[name] = dict(mode=mode, hz=rate, frames=n, voices=voices, style=style, budget_us=n * 1e6 / rate,
                           blocks_per_round=blocks, rounds=reps, **check,
                           model_hit_fraction=round(1 - trace["model_misses"] / trace["model_line_refs"], 8),
                           rows={v: compact(data) for v, data in stats.items()}, paired=comparisons)
        # Secondary comparison requested at review: recompiling the original
        # receiver avoids the new boundary. Never changes the primary gate.
        if "A0-cl" in observed:
            cases[name]["paired_native_clang"] = {
                v: pair(observed[v], observed["A0-cl"], stats[v], stats["A0-cl"])
                for v in GROUPS[mode] if v.startswith(("R/", "RH/"))
            }
    decisions = {}
    if not pilot:
        for scope, names in GATE["primary"].items():
            for lang in KERNELS:
                failed = []
                for name in names:
                    prefix = scope if CASES[name][0] == "p" else CASES[name][0].upper()
                    if not all(v[-1] for v in cases[name]["paired"][prefix + "/" + lang].values()):
                        failed.append(name)
                decisions[scope + "/" + lang] = dict(passed=not failed, failed=failed)
    return dict(schema=1, measurement=meta, build=build, gate=GATE, edges=checks["edges"],
                verified_timed_float32=timed_floats, float32_bit_mismatches=0, max_abs_error=0, rms_error=0,
                columns=COLUMNS, paired_columns=PAIR_COLUMNS, cases=cases, decisions=decisions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("output", type=Path)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", args.name):
        parser.error("Invalid run name")
    result = report(BASE / args.name, args.pilot)
    encoded = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with args.output.open("x", encoding="utf-8", newline="\n") as file:
        file.write(encoded + "\n")
    print(result["measurement"]["runs"], "runs;", result["verified_timed_float32"], "float32 values checked")
