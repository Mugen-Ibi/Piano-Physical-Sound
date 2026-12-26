"""Summaries over all observations, plus separate matched-run statistics."""
import math
import statistics as st

EMPTY = 1024
DISTRIBUTION = ("mean", "p50", "p95", "p99", "p99.9", "max")
GROUP = ["calls", "misses", "miss_pct"] + [f"{q}_{unit}" for unit in ("us", "cycles") for q in DISTRIBUTION]
RUN = ["thread_id", "cpu100", "loop_ticks", "init_ticks", "first_ticks", "first_cycles",
       "worst_index", "worst_ticks", "cycles_at_worst", "misses", "max_consecutive",
       "max_backlog_us", "max_load_100ms_pct", "max_load_1s_pct",
       "warm_mean_cycles", "warm_p99_cycles", "warm_mean_us", "warm_p99_us"]
HEAP = ["new", "bytes_requested", "delete"]
MEMORY = ["working_set", "peak_working_set", "private_commit", "faults"]


def rank(ordered, numerator, denominator=100):
    return ordered[(len(ordered) * numerator - 1) // denominator]


def dist(values, scale=1):
    a = sorted(values)
    return [round(v * scale, 3) for v in (sum(a) / len(a), st.median(a), rank(a, 95), rank(a, 99),
                                         rank(a, 999, 1000), a[-1])]


def group(samples, case, hz):
    ticks, cycles = zip(*samples)
    late = sum(x * case.rate > hz * case.block for x in ticks)
    return [len(samples), late, round(100 * late / len(samples), 6), *dist(ticks, 1e6 / hz), *dist(cycles)]


def worst_load(values, width, budget):
    if width > len(values):
        return None
    peak = current = sum(values[:width])
    for i in range(width, len(values)):
        current += values[i] - values[i - width]
        peak = max(peak, current)
    return round(100 * peak / (budget * width), 3)


def trial(case, meta, samples, warm):
    ticks = [t for t, _ in samples]
    hz = meta["hz"]
    limit = hz * case.block
    misses = streak = longest = backlog = peak = 0
    for t in ticks:
        delta = t * case.rate - limit
        misses += delta > 0
        streak = streak + 1 if delta > 0 else 0
        longest = max(longest, streak)
        backlog = max(0, backlog + delta)
        peak = max(peak, backlog)
    worst = ticks.index(max(ticks))
    load = [worst_load(ticks, math.ceil(case.rate / (d * case.block)), limit / case.rate) for d in (10, 1)]
    wt, wc = zip(*samples[warm:])
    return [meta["thread_id"], meta["cpu100"], meta["loop_ticks"], meta["init_ticks"], *samples[0],
            worst, *samples[worst], misses, longest, round(peak * 1e6 / (hz * case.rate), 3), *load,
            round(sum(wc) / len(wc), 3), rank(sorted(wc), 99), round(sum(wt) * 1e6 / (len(wt) * hz), 3),
            round(rank(sorted(wt), 99) * 1e6 / hz, 3)]


def summarize(case, events, data):
    meta, samples = zip(*data)
    hz = meta[0]["hz"]
    if any(m["hz"] != hz or m["msvc"] != meta[0]["msvc"] for m in meta):
        raise ValueError("Inconsistent timer or compiler")
    warm = math.ceil(3 * case.rate / (10 * case.block))
    strikes = {t // case.block for t, kind, *_ in events if kind == 1}
    changes = {t // case.block for t, *_ in events}
    groups = {k: [] for k in ("all", "warm", "strike", "boundary", "ordinary")}
    for run in samples:
        groups["all"].extend(run)
        groups["warm"].extend(run[warm:])
        for i, x in enumerate(run):
            if i in strikes:
                groups["strike"].append(x)
            if i >= warm and i not in changes and strikes:
                crosses = i * case.block // 1024 != (i + 1) * case.block // 1024
                groups["boundary" if crosses else "ordinary"].append(x)
    cpu = sum(m["cpu100"] for m in meta)
    seconds = len(data) * case.frames / case.rate
    result = dict(hz=hz, msvc=meta[0]["msvc"],
                  groups={k: group(v, case, hz) for k, v in groups.items() if v},
                  trials=[trial(case, m, r, warm) for m, r in data],
                  loop_cpu_pct=round(cpu * 1e-5 / seconds, 3),
                  output_MB_per_s=round(len(data) * case.frames * 8e-6 * hz / sum(t for t, _ in groups["all"]), 3))
    for k in ("before", "ready", "done", "construction", "playback", "destruction"):
        result[k] = [m[k] for m in meta]
    if "empty" in meta[0]:
        empty = [sample for m in meta for sample in m["empty"]]
        if len(empty) != EMPTY * len(meta):
            raise ValueError("Incomplete empty timer control")
        t, c = zip(*empty)
        result["empty"] = dist(t, 1e6 / hz) + dist(c)
        result["empty_mean_pct_of_all_us"] = round(
            100 * sum(t) * case.blocks / (EMPTY * sum(t for t, _ in groups["all"])), 4)
    # Keep chronological changes visible. Ignore partial windows only here.
    width = 10 * case.rate // case.block
    if case.blocks >= width:
        result["load_10s_pct"] = [
            [round(100 * sum(t for t, _ in r[j:j + width]) * case.rate / (hz * width * case.block), 3)
             for j in range(0, case.blocks - width + 1, width)] for r in samples]
    return result


def paired(a, b):
    result = {}
    for metric in ("first_cycles", "warm_mean_cycles", "warm_p99_cycles", "warm_mean_us", "warm_p99_us"):
        j = RUN.index(metric)
        delta = sorted(100 * (y[j] / x[j] - 1) for x, y in zip(a["trials"], b["trials"], strict=True))
        result[metric] = [round(v, 3) for v in (rank(delta, 25), st.median(delta), rank(delta, 75))]
    return result
