"""R39q. Regenerate paired statistics from raw runs and summarize the frozen gates."""
import argparse
import json
from pathlib import Path
import statistics as st

import linked as q


def rounded(x):
    return round(x, 6)


def window(runs, section):
    # Timing quantiles are within each run. Do not pool independent starts
    # (or use a median of maxima to characterize the worst callback).
    v = [dict(zip(q.stats.GROUP, x[section], strict=True)) for x in runs]
    calls = sum(x["calls"] for x in v)
    misses = sum(x["misses"] for x in v)
    q.require(calls > 0 and 0 <= misses <= calls, "Invalid call counts")
    timing = [rounded(st.median(x[k] for x in v)) for k in q.stats.GROUP[3:]]
    return dict(calls=calls, misses=misses, percent=rounded(100*misses/calls), median=timing,
                maximum_us=max(x["max_us"] for x in v), maximum_cycles=max(x["max_cycles"] for x in v))


def arm(group, runs):
    result = dict(
        first_over=sum(r["metrics"]["first_late"] for r in runs),
        first_median_us=rounded(st.median(r["metrics"]["first_us"] for r in runs)),
        first_median_cycles=rounded(st.median(r["metrics"]["first_cycles"] for r in runs)),
        longest_streak=max(r["metrics"]["streak"] for r in runs),
        cpu_mean_pct=rounded(st.mean(r["cpu_pct"] for r in runs)),
        peak_resident_b=max(r["memory"][1] for r in runs),
        max_commit_b=max(r["memory"][2] for r in runs),
        loop_heap=[sum(r["heap"][i] for r in runs) for i in range(3)],
    )
    names = ("all", "clock")
    if group == "cold":
        names += tuple(q.confirm.SEGMENTS)
    else:
        names += ("warm", "strike")
        result.update(
            strikes=sum(r["attacks"] for r in runs),
            strikes_with_miss_in_5=sum(r["strike_with_miss"] for r in runs),
            misses_within_5=sum(r["near_miss"] for r in runs),
            worst_backlog_us=max(r["trial"][q.stats.RUN.index("max_backlog_us")] for r in runs),
        )
    result.update({name: window(runs, name) for name in names})
    return result


def compact(row):
    result = {k: v for k, v in row.items() if k not in ("changes", "trials")}
    result["changes"] = {
        key: {k: rounded(v) for k, v in vals.items() if k != "paired"} for key, vals in row["changes"].items()
    }
    runs = row["trials"]
    labels = [q.BASE, row["other"]]
    q.require(row["n"] == len(runs) == sum(f for x, y, f in runs) * 2, "Unbalanced comparison")
    for i, label in enumerate(labels):
        r = arm(row["name"], [s[i] for s in runs])
        q.require(r["all"]["misses"] == row["misses"][i] and not any(r["loop_heap"]),
                  "Invalid deadlines or heap activity")
        result[label] = r
    return result


def decision(rows):
    goals, flags, self_flags = [], [], []
    for row in rows:
        name, backend, other = (row[k] for k in ("name", "backend", "other"))
        if any(row["flags"].values()):
            out = self_flags if other == q.SAME else flags
            out.append([backend, name, [k for k, v in row["flags"].items() if v]])
        if other != q.OTHER or backend != "sse2" or name not in ("cold", "held"):
            continue
        ctrl, = [s for s in rows if s["other"] == q.SAME and s["backend"] == backend and s["name"] == name]
        prefix = "first_" if name == "cold" else "warm_mean_"
        for kind in ("us", "cycles"):
            key = prefix + kind
            d, same = row["changes"][key], ctrl["changes"][key]["median"]
            goals.append(dict(name=name, key=key, median=rounded(d["median"]), self=rounded(same),
                              met=d["median"] < min(0., same), order_reversal=d["baseline_first"] *
                              d["other_first"] < 0))
    return dict(goals=goals, flags=flags, self_flags=self_flags)


def batch(source, test):
    data = q.replay(source)
    q.require(data["plan"]["test"] == test, "Unexpected test")
    expected = [(k["case"], k["backend"], k["other"]) for k in q.jobs(test)]
    rows = data.pop("results")
    found = [(r["name"], r["backend"], r["other"]) for r in rows]
    q.require(found == sorted(set(expected)) and all(r["n"] == q.PAIRS[test] for r in rows),
              "Missing experimental conditions")
    data["comparison"] = decision(rows)
    data["results"] = [compact(r) for r in rows]
    data["launches"] = 2*sum(r["n"] for r in rows)
    data["calls"] = sum(r[t]["all"]["calls"] for r in data["results"] for t in (q.BASE, r["other"]))
    return data


def merge(batches):
    signatures = {q.sha(json.dumps(x["plan"]["builds"], sort_keys=True).encode()) for x in batches}
    q.require(len(signatures) == 1 and len({(x["hz"], x["msvc"]) for x in batches}) == 1,
              "Different builds or clocks")
    index = {a["plan"]["test"]: a for a in batches}
    q.require(len(index) == len(batches) and set(index) == set(q.SEEDS), "Missing or duplicate trials")
    goals = [g for b in batches for g in b["comparison"]["goals"]]
    q.require(len(goals) == 4, "Missing primary outcomes")
    return dict(id="R39q", summarizer=q.build.digest(Path(__file__)), timing=q.stats.GROUP[3:],
                launches=sum(b["launches"] for b in batches), calls=sum(b["calls"] for b in batches),
                primary=all(g["met"] for g in goals),
                needs_review=any(b["comparison"]["flags"] or b["comparison"]["self_flags"] for b in batches),
                batches=index)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for tag in q.SEEDS:
        p.add_argument(tag, type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    res = []
    for tag in q.SEEDS:
        r = batch(getattr(args, tag), tag)
        print(tag, r["calls"], r["comparison"], flush=True)
        res.append(r)
    summary = merge(res)
    q.save(args.out, summary)
    print(summary["launches"], summary["calls"], summary["primary"], summary["needs_review"])
