"""R38l. Keep paired per-launch contrasts separate from pooled callback distributions."""

from collections import defaultdict
from statistics import fmean, median

import plan
from plan import require, stats

WINDOWS = ("all", "initial", "retrigger", "early", "free", "release")
METRICS = ("us", "cycles")


def contrast(basis, other, first):
    require(
        len(basis) == len(other) == len(first) == 8 and sum(first) == 4 and min(basis) > 0, "Unbalanced pair"
    )
    delta = [100.0 * (test / ref - 1.0) for test, ref in zip(other, basis, strict=True)]
    return {
        "reference": median(basis),
        "candidate": median(other),
        "median_pct": median(delta),
        "min_pct": min(delta),
        "max_pct": max(delta),
        "faster": sum(d < 0 for d in delta),
        "equal": delta.count(0),
        "slower": sum(d > 0 for d in delta),
        "ab_pct": median(d for d, ab in zip(delta, first, strict=True) if ab),
        "ba_pct": median(d for d, ab in zip(delta, first, strict=True) if not ab),
        "changes_pct": delta,
    }


def summarize_cost(samples, hz, batch=1):
    t, c = zip(*samples)
    return {"n": len(samples), "us": stats.dist(t, 1e6 / (hz * batch)), "cycles": stats.dist(c, 1.0 / batch)}


def contrasts(values, position):
    output = {}
    for setting in sorted(values):
        rows = values[setting]
        group = output[setting] = {}
        require(set(rows) == set(plan.MODELS), "Missing participant")
        for a, b in plan.PAIRS:
            require(set(rows[a]) == set(rows[b]) == set(range(8)), "Incomplete tours")
            order = [position[setting][a][i] < position[setting][b][i] for i in range(8)]
            group[b + "-" + a] = {
                unit: contrast([rows[a][i][j] for i in range(8)], [rows[b][i][j] for i in range(8)], order)
                for j, unit in enumerate(METRICS)
            }
    return output


def system_record(meta, samples):
    hz = meta["hz"]
    return {
        "cpu_pct": 100 * (meta["cpu100"] * 1e-7) / (meta["loop_ticks"] / hz),
        "wall_ms": 1000 * meta["loop_ticks"] / hz,
        "init_ms": 1000 * meta["init_ticks"] / hz,
        "ready_private_delta": meta["ready"][2] - meta["before"][2],
        "peak_working_set": meta["done"][1],
        "private_commit": meta["done"][2],
        "playback_faults": meta["done"][3] - meta["ready"][3],
        "heap_bytes": meta["construction"][1],
        "heap_calls": meta["construction"][0],
        "max_us": max(pair[0] for pair in samples) * 1e6 / hz,
    }


def analyze(guide, done, marks, captures):
    require(guide["jobs"] == plan.schedule(), "Unexpected order")
    (hz,) = {m["hz"] for m in marks.values()}
    phases = defaultdict(list)
    position = defaultdict(lambda: defaultdict(dict))
    values = defaultdict(lambda: defaultdict(dict))
    groups, memory, clock = {}, defaultdict(list), defaultdict(list)
    total_calls = 0
    wall, failed = 0, 0
    layouts, transitions = {}, defaultdict(list)
    rows = 0
    for job, mark, meta, times, empty in captures:
        require(list(job) == guide["jobs"][rows], "Out of order")
        tour, width, rate, keys, name = job
        group = f"{width}/{rate}/{keys}"
        clock[(width, bool(rate))].extend(empty)

        def save(phase, sample, typical, row=rows, active=job):
            run, simd, hz_rate, notes, instrument = active
            k = f"{simd}/{hz_rate}/{notes}/{phase}"
            require(run not in values[k][instrument], "Repeated clock row")
            position[k][instrument][run] = row
            values[k][instrument][run] = typical
            dest = k + "/" + instrument
            phases[dest].extend(sample)
            groups[dest] = (hz_rate, notes)

        if not rate:
            layout = {k: mark[k] for k in ("key_bytes", "bank_bytes", "observations")}
            require(layout == layouts.setdefault(width + "/" + name, layout), "Changed layout")
            for key, segments in times.items():
                for phase, batch in segments.items():
                    require(len(batch) == 64, "Missing batch")
                    ticks, cycles = zip(*batch)
                    save(f"{key}/{phase}", batch, (median(ticks) * 1e6 / (hz * 32), median(cycles) / 32))
                current = values[f"{group}/{key}/transition"][name][tour]
                following = values[f"{group}/{key}/next"][name][tour]
                for col, unit in enumerate(METRICS):
                    transitions[f"{width}/{key}/{name}/{unit}"].append(current[col] - following[col])
        else:
            c = plan.case(rate, keys)
            sub = defaultdict(list)
            sub["all"] = times
            for i, item in enumerate(times):
                sub[plan.window(c, i)].append(item)
            require(
                set(sub) == set(WINDOWS) and sum(len(sub[s]) for s in WINDOWS[1:]) == c.blocks, "Bad windows"
            )
            for phase, seq in sub.items():
                t, z = zip(*seq)
                save(phase, seq, (fmean(t) * 1e6 / hz, fmean(z)))
            total_calls += len(times)
            wall += meta["loop_ticks"]
            failed += sum(t * rate > hz * c.block for t, _ in times)
            memory[group + "/" + name].append(system_record(meta, times))
        rows += 1
    require(rows == len(guide["jobs"]), "Missing execution")
    pooled = {}
    for key, samples in sorted(phases.items()):
        rate, n = groups[key]
        if not rate:
            pooled[key] = summarize_cost(samples, hz, 32)
        else:
            pooled[key] = stats.group(samples, plan.case(rate, n), hz)
    require(
        sum(r[0] for k, r in pooled.items() if "/all/" in k) == total_calls
        and sum(r[1] for k, r in pooled.items() if "/all/" in k) == failed,
        "Counting error",
    )
    return {
        "version": "R38l",
        "method": guide["provenance"],
        "host": guide["system"],
        "started": guide["started"],
        "end": done,
        "executions": rows,
        "events_and_render_calls": total_calls,
        "render_loop_seconds": wall / hz,
        "misses": failed,
        "hz": hz,
        "scales": {
            "full": list(stats.GROUP),
            "batch_32_per_key": list(stats.DISTRIBUTION),
            "system": list(stats.DISTRIBUTION),
        },
        "layout": layouts,
        "pooled": pooled,
        "paired": contrasts(values, position),
        "transition_minus_next": {k: stats.dist(v) for k, v in transitions.items()},
        "system": {
            k: {col: stats.dist([r[col] for r in group]) for col in group[0]} for k, group in memory.items()
        },
        "timer": {
            f"{width}/{'capacity' if engine else 'key'}": summarize_cost(group, hz)
            for (width, engine), group in clock.items()
        },
    }
