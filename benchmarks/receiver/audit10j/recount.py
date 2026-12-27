"""Read-only independent recount of the frozen A10j files. No engine or report imports."""
import hashlib
import json
import random
import struct
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import chain, permutations, product
from math import ulp
from pathlib import Path
from statistics import median

ROOT = Path(sys.argv[1]).resolve()
PARENTS = ("base", "direct36")
VERSIONS = "P E D0 T0 T1 D1".split()
PAIRS = "P-E D0-T0 D1-T1 D0-D1 T0-T1 P-D0 E-T0".split()
PRIMARY = {"idle", "idle_cc", "charged", "sweep"}
ACTIVE = {"open", "repeat", "open_cc", "after", "half", "fall"}
ORIGINAL = PRIMARY | ACTIVE | {"burst", "sparse", "entry"}
ENTRY = {"entry", "entry0", "entryL", "many0", "many17", "manyL", "warm0", "warm17", "warmL"}
SAMPLE = struct.Struct("<QQII")
WINDOWS = ("all", "strike", "following")
ROUNDS = range(6)


def read(path):
    return json.loads((ROOT / path).read_bytes())


def digest(path):
    with (ROOT / path).open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest()


def require(ok, *where):
    if not ok:
        raise ValueError(where)


def grid():
    cases = read("inputs.json")
    axes = product((48000, 96000), (1, 2), (127, 192), (0, 3), ORIGINAL | ENTRY)
    ids = {"-".join(map(str, values)) for values in axes}
    require(len(cases) == 336 and {x["id"] for x in cases} == ids, "grid")
    for x in cases:
        name, n = x["case"], x["n"]
        require(x["id"] == "-".join(str(x[k]) for k in ("hz", "width", "n", "phase", "case")), x["id"])
        pre = any(t == 1 and v > 0 for _, t, _, v in x["before"])
        require(pre == (name in ACTIVE or name.startswith("warm")), name)
        if pre:
            require(not any(e[1:3] == [3, 120] for e in x["ev"]), name)
        if name in ENTRY:
            pos = 0 if name.endswith("0") else n - 1 if name.endswith("L") else 17
            keys = (60,) if name.startswith("entry") else range(21, 109)
            before = [[0, 3, 64, 127]] + ([[0, 1, k, 100] for k in keys] if pre else [])
            require(x["calls"] == 256 and x["before"] == before and
                    x["ev"] == [[128*n+pos, 1, k, 100] for k in keys], x["id"])
    return cases


def ordered(cases, mode):
    if mode == "preflight":
        return [x for x in cases if (x["hz"], x["n"], x["phase"]) == (48000, 127, 3)
                and x["case"] in ENTRY | {"repeat", "fall", "charged", "sweep"}]
    seq = cases.copy()
    random.Random(10107).shuffle(seq)
    return seq


def records(mode, cases, meta):
    directory = ROOT / mode
    reps = 6 if mode == "formal" else 1
    seq = ordered(cases, mode)
    start, end = read(directory/"start.json"), read(directory/"done.json")
    require(start["mode"] == mode and start["cpu"] == 2 and start["qpc"] == 10000000, mode)
    require(start["lock"] == end["lock"] == digest("lock.json") and
            end["inputs"] == digest("inputs.json") and len(seq) == end["groups"], mode)
    empty = list(SAMPLE.iter_unpack((directory/"empty.bin").read_bytes()))
    require(len(empty) == 4096 and all(s[2:] == (2, 0) for s in empty), mode, "empty")
    meta.update(start=start, end=end, trials=0, calls=0, pcm={},
                overhead={key: stats([v[j] for v in empty]) for j, key in enumerate(("ticks", "cycles"))})
    with (directory/"calls.bin").open("rb") as calls, (directory/"runs.jsonl").open("rb") as runs:
        for i, x in enumerate(seq):
            counts = [0] * x["calls"]
            for offset, *_ in x["ev"]:
                counts[offset // x["n"]] += 1
            order = [[VERSIONS[(i + r + p) % 6] for p in (0, 1, 5, 2, 4, 3)] for r in range(reps)]
            if reps == 6:
                require(all(len(set(col)) == 6 for col in zip(*order)), i)
                require(Counter(uv for row in order for uv in zip(row, row[1:])) ==
                        Counter(permutations(VERSIONS, 2)), i)
            for parent in PARENTS[::(-1)**i]:
                samples, pcm = defaultdict(list), set()
                for r, row in enumerate(order):
                    for version in row:
                        trial = json.loads(next(runs))
                        require((trial["case"], trial["parent"], trial["rep"], trial["v"], trial["position"])
                                == (x["id"], parent, r, version, calls.tell()), trial)
                        raw = calls.read(x["calls"] * SAMPLE.size)
                        require(hashlib.sha256(raw).hexdigest() == trial["ticks_hash"], trial)
                        data = list(SAMPLE.iter_unpack(raw))
                        require([s[3] for s in data] == counts and
                                all(t and c and cpu == 2 for t, c, cpu, _ in data), trial)
                        pcm.add(trial["sha"])
                        samples[version].append(data)
                        meta["trials"] += 1
                        meta["calls"] += len(data)
                key = parent + "-" + x["id"]
                require(len(pcm) == 1 and len(bytes.fromhex(next(iter(pcm)))) == 32, key, pcm)
                meta["pcm"][key] = pcm.pop()
                yield x, parent, samples, order
        require(not runs.read() and not calls.read(1), mode, "trailing data")


def stats(values):
    a = sorted(values)
    n = len(a)
    # Keep the exact central midpoint. Upper percentiles are empirical ranks, never interpolated.
    return [sum(a) / n, (a[(n-1)//2] + a[n//2]) / 2,
            a[(95*n-1)//100], a[(99*n-1)//100], a[(999*n-1)//1000], a[-1]]


def profile(runs, window, x, freq):
    rows = [row[window] for row in runs]
    late = [{j for j, sample in enumerate(row) if sample[0]*x["hz"] > x["n"]*freq} for row in rows]
    levels = [*rows, list(chain.from_iterable(rows))]
    ticks, cycles = [[stats([s[idx] for s in row]) for row in levels] for idx in (0, 1)]
    return late, ticks, cycles


def compare(left, right, first, count):
    a, b = left[0], right[0]
    added = [len(y - x) for x, y in zip(a, b)]
    removed = [len(x - y) for x, y in zip(a, b)]
    changes = [x-y for x, y in zip(added, removed)]
    flags = {"missed": sum(changes) > 0}
    recurs = {"misses": sum(d > 0 for d in changes) >= 2}
    for key, label, idx, threshold in (("median", "p50", 1, 105), ("p99", "p99", 3, 110)):
        worse = [int(y[idx]*2)*100 > int(x[idx]*2)*threshold for x, y in zip(left[1], right[1])]
        flags[key] = worse[-1]
        recurs[label] = sum(worse[:-1]) >= 2
    ratios = [median(Fraction(int(rhs[r][1]*2), int(lhs[r][1]*2)) for r in ROUNDS)
              for lhs, rhs in zip(left[1:], right[1:])]
    return dict(calls=count*6, added=added, removed=removed, deltas=changes, candidate_first=first,
                common=sum(len(x & y) for x, y in zip(a, b)), flags=flags,
                repeated=[k for k, v in recurs.items() if v], ratios=ratios)


def totals(rows, primary=False):
    values = list(rows.values())
    common = sum(v["common"] for v in values)
    plus, minus = [sum(sum(v[k]) for v in values) for k in ("added", "removed")]
    out = dict(conditions=len(rows), calls=sum(v["calls"] for v in values),
               additional=plus, resolved=minus, both=common, misses=[common+minus, common+plus],
               alarms=sum(any(v["flags"].values()) for v in values),
               repeated=sum(bool(v["repeated"]) for v in values),
               rounds=[sum(v["deltas"][i] for v in values) for i in ROUNDS],
               p50_change_medians={key: float(100*(median(v["ratios"][i] for v in values)-1))
                                   for i, key in enumerate(("us", "cycles"))})
    for flag, name in enumerate(("ref_first", "candidate_first")):
        ds = [d for v in values for first, d in zip(v["candidate_first"], v["deltas"]) if first == flag]
        require(len(ds) == len(rows)*3, name)
        out[name], out[name+"_trials"] = sum(ds), len(ds)
    if primary:
        require(len(values) == 8, "primary")
        out["passed"] = sum(max(v["ratios"]) < Fraction(19, 20) for v in values)
    return out


def summarize(groups):
    all_rows = groups["all"]
    def subset(names, width=None):
        return {k: v for k, v in all_rows.items() if k.split("-")[-1] in names and
                (width is None or int(k.split("-")[1]) == width)}
    primary = {f"{name}-{w}": totals(subset({name}, w), True) for name, w in product(sorted(PRIMARY), (1, 2))}
    out = dict(all=totals(all_rows), original=totals(subset(ORIGINAL)), primary=primary,
               prestruck=totals(subset(ACTIVE | {"warm0", "warm17", "warmL"})),
               passed_speed=all(x["passed"] >= 6 for x in primary.values()))
    for window, rows in groups.items():
        if window != "all":
            out[window] = {name: totals({k: v for k, v in rows.items() if k.endswith("-"+name)})
                           for name in sorted(ENTRY)}
        out[window+"_alerts"] = {k: [m for m, yes in v["flags"].items() if yes]
                                 for k, v in rows.items() if any(v["flags"].values())}
        out[window+"_repeated"] = {k: v["repeated"] for k, v in rows.items() if v["repeated"]}
    return out


def family(data):
    pairs = {key: summarize(v) for key, v in data.items()}
    recurring = {}
    for window in WINDOWS:
        sets = {k: set(v[window+"_repeated"]) for k, v in pairs.items()}
        normal, controls = sets["P-E"], sets["D0-D1"] | sets["T0-T1"]
        recurring[window] = dict(normal=len(normal), self=len(controls), any=len(set.union(*sets.values())),
                                 both=sorted(normal & controls), normal_only=sorted(normal - controls))
    return dict(comparisons=pairs, recurring=recurring,
                primary_passed=all(pairs[k]["passed_speed"] for k in PAIRS[:3]),
                hold_for_recurrence=any(v["normal"] for v in recurring.values()))


def check(actual, saved, label, diffs):
    if isinstance(actual, dict) and isinstance(saved, dict):
        for key in sorted(actual.keys() | saved.keys()):
            if key not in actual or key not in saved:
                diffs.append([label + "/" + key, "missing key"])
            else:
                check(actual[key], saved[key], label + "/" + key, diffs)
    elif isinstance(actual, float) and isinstance(saved, (int, float)):
        # A group median of printed six-place changes can incur two half-units.
        limit = 1.000001e-6 if "/p50_change_medians/" in label else 0.500001e-6
        if abs(actual-saved) > limit + 2*ulp(actual):
            diffs.append([label, actual, saved])
        return
    elif actual != saved:
        diffs.append([label, actual, saved])


def overlap(pairs):
    """Separate overlap by condition from overlap on the same adverse metric."""
    result = {}
    for w in WINDOWS:
        key = w+"_repeated"
        normal = pairs["P-E"][key]
        self_alerts = defaultdict(set)
        for control in ("D0-D1", "T0-T1"):
            for case, metrics in pairs[control][key].items():
                self_alerts[case].update(metrics)
        result[w] = dict(normal=len(normal), same_case=len(normal.keys() & self_alerts.keys()),
                         same_metric=sum(bool(set(v) & self_alerts.get(k, set())) for k, v in normal.items()),
                         counts=Counter(chain.from_iterable(normal.values())))
    return result


def recount():
    lock, start, done = [read(k+".json") for k in ("lock", "start", "done")]
    require(lock["seed"] == 10107 and lock["cpu"] == 2 and lock["id"] == "A10j", lock)
    require(digest("lock.json") == start["lock"] and digest("start.json") == done["start"], "lock")
    for name, sha in lock["staged"].items():
        require(digest(name) == sha, name)
    cases = grid()
    analysis, details = {}, {}
    by_parent = {p: {k: defaultdict(dict) for k in PAIRS} for p in PARENTS}
    for mode in ("preflight", "formal"):
        for name, sha in done["files"][mode].items():
            require(digest(Path(mode)/name) == sha, mode, name)
        meta = analysis[mode] = {"parents": {}}
        for x, parent, samples, order in records(mode, cases, meta):
            if mode == "preflight":
                continue
            cid = x["id"]
            key = parent+"-"+cid
            windows = {"all": slice(None)}
            if x["case"] in ENTRY:
                windows.update(strike=slice(128, 129), following=slice(129, 133))
            details[key] = (order, {})
            for section, span in windows.items():
                length = len(range(x["calls"])[span])
                profiles = {k: profile(v, span, x, meta["start"]["qpc"]) for k, v in samples.items()}
                details[key][1][section] = profiles
                for pair in PAIRS:
                    a, b = pair.split("-")
                    first = [row.index(b) < row.index(a) for row in order]
                    by_parent[parent][pair][section][cid] = compare(profiles[a], profiles[b], first, length)
    require(analysis["preflight"]["pcm"].items() <= analysis["formal"]["pcm"].items(), "preflight")
    formal = analysis["formal"]
    formal["parents"] = {p: family(data) for p, data in by_parent.items()}
    # Only after finishing the calculation, open the archived report.
    report = read("report/summary.json")
    require(report["id"] == "A10j" and report["metrics"] ==
            ["mean", "median", "p95", "p99", "p999", "maximum"], "header")
    diffs = []
    for key, value in dict(lock=lock, start=start, done=done, analysis=analysis).items():
        check(value, report[key], key, diffs)
    require(set(report["details"]) == {k+".json" for k in details}, "details")
    for key, (order, windows) in details.items():
        path = Path("report/details")/(key+".json")
        require(digest(path) == report["details"][path.name], key)
        parent, cid = key.split("-", 1)
        saved = read(path)
        require((saved["parent"], saved["case"], saved["order"], saved["pcm"]) ==
                (parent, cid, order, formal["pcm"][key]), key)
        for window, profiles in windows.items():
            label = key+"/"+window
            group = saved["sections"][window]
            for v, (late, ticks, cycles) in profiles.items():
                for j in range(7):
                    rec = group["sections"][v]
                    if j == 6:
                        check(sum(map(len, late)), rec["pooled"]["misses"], label+"/"+v+"/late", diffs)
                    else:
                        check(len(late[j]), rec["rounds"]["misses"][j], label+"/"+v+"/late", diffs)
                    for metric, expected in (("us", ticks[j]), ("cycles", cycles[j])):
                        observed = rec["rounds"][metric][j] if j < 6 else rec["pooled"][metric]
                        for index, value in enumerate(expected):
                            check(float(value)/(10 if metric == "us" else 1), observed[index],
                                  f"{label}/{v}/{j}/{metric}/{index}", diffs)
            for pair in PAIRS:
                row = by_parent[parent][pair][window][cid]
                ref = group["pairs"][pair]
                for k in ("added", "removed", "candidate_first", "deltas", "flags", "common", "calls"):
                    check(row[k], ref[k], label+"/"+pair+"/"+k, diffs)
                for metric, ratio in zip(("us", "cycles"), row["ratios"]):
                    check(float((ratio-1)*100), ref[metric]["paired"][1], label+"/"+pair+"/"+metric, diffs)
                    check(ratio < Fraction(19, 20), ref[metric]["below_minus_five"], label+"/"+pair+"/"+metric, diffs)
    errors = []
    overlaps = {}
    for parent, family_data in formal["parents"].items():
        overlaps[parent] = overlap(family_data["comparisons"])
        for pair, data in family_data["comparisons"].items():
            ref = report["analysis"]["formal"]["parents"][parent]["comparisons"][pair]
            for section in ("all", "original", "prestruck", "primary", "strike", "following"):
                groups = [None] if section in ("all", "original", "prestruck") else data[section]
                for k in groups:
                    a, b = data[section], ref[section]
                    if k is not None:
                        a, b = a[k], b[k]
                    for m in ("us", "cycles"):
                        errors.append(abs(a["p50_change_medians"][m] - b["p50_change_medians"][m]))
    return analysis, diffs, dict(overlap=overlaps, aggregate_values=len(errors),
                                 beyond_one_rounding=sum(e > 0.500001e-6 for e in errors),
                                 max_abs_pp=max(errors), summary_sha256=digest("report/summary.json"))


if __name__ == "__main__":
    result, differences, extra = recount()
    print(json.dumps(dict(analysis=result, audit=extra, mismatches=len(differences), examples=differences[:30]),
                     ensure_ascii=False, indent=1, sort_keys=True))
    sys.exit(bool(differences))
