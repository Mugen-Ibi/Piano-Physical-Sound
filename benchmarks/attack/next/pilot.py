"""R41 paired estimation. Reuse R31 metrics with per-launch executable checks."""

import argparse
import json
import random
import statistics as st
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

from build import MODELS, driver, fb, inputs, ledger, r31, require, signals

SEED = 4111
PAIRS = 8
COUNT = 7
ARMS = (*MODELS[1:], "self")
METRICS = ("cycles", "us", "transition_cycles", "tail_cycles")


def schedule():
    rng = random.Random(SEED)
    jobs = []
    for case in fb.cases():
        for arm in ARMS:
            # Assign indices before the global shuffle. Each matched pair
            # stays contiguous and keeps its original order.
            for i, order in enumerate(fb.order(("base", arm), PAIRS, rng)):
                jobs.append({"case": list(case), "arm": arm, "index": i, "order": list(order)})
    rng.shuffle(jobs)
    return jobs


def info(root):
    return {
        "id": "R41",
        "inputs": inputs(root),
        "scripts": driver(),
        "proof": ledger.digest(root / "proof.json"),
        "timer": ledger.digest(__file__),
        "seed": SEED,
        "pairs": PAIRS,
        "count": COUNT,
        "transitions": [[1152, 4992], [4992, 6144]],
        "jobs": schedule(),
    }


def subject(label):
    return "base" if label == "self" else label


def run(root, path):
    pcm = signals(root)
    start = info(root)
    path.mkdir(parents=True)
    ledger.write_new(
        path / "plan.json", {"setup": start, "host": ledger.environment(), "started": ledger.timestamp()}
    )
    clock = None
    with (
        (path / "runs.jsonl").open("x", encoding="utf8", newline="\n") as out,
        tempfile.TemporaryDirectory(dir=path) as tmp,
    ):
        raw, tape = Path(tmp) / "result.f32", Path(tmp) / "tape.bin"
        for number, job in enumerate(start["jobs"]):
            case = tuple(job["case"])
            for label in job["order"]:
                name = subject(label)
                exe = fb.exe(root / name, "full")
                digest = ledger.digest(exe)
                require(start["inputs"][name]["binaries"]["full"] == digest, "Changed program")
                with raw.open("wb"):
                    pass
                sample = subprocess.check_output([exe, *map(str, case), str(COUNT), "0", raw, tape])
                hz, values = r31.inspect(sample, COUNT)
                checked = ledger.digest(raw)
                if clock is None:
                    clock = hz
                require(clock == hz and checked == pcm[case] and ledger.digest(exe) == digest, "Trial changed")
                print(
                    json.dumps(
                        {
                            "number": number,
                            "label": label,
                            "exe": digest,
                            "hz": hz,
                            "sha": checked,
                            "raw": values,
                        },
                        separators=(",", ":"),
                    ),
                    file=out,
                    flush=True,
                )
            if (number + 1) % 32 == 0:
                print(ledger.timestamp(), number + 1, len(start["jobs"]), flush=True)
    require(signals(root) == pcm and info(root) == start, "Changed inputs")
    ledger.write_new(
        path / "done.json",
        {
            "plan": ledger.digest(path / "plan.json"),
            "ended": ledger.timestamp(),
            "output": ledger.digest(path / "runs.jsonl"),
        },
    )


def values(row):
    metrics = [r31.metrics(x) for x in row["raw"][1:]]
    return {k: st.median(x["ticks" if k == "us" else k] for x in metrics) for k in METRICS}


def compare(case, arm, pairs):
    require(len(pairs) == PAIRS and len({r[0] for r in pairs}) == PAIRS, "Missing pairs")
    ordered = sorted(pairs)
    ratios = []
    for i, first, left, right in ordered:
        require(left["hz"] == right["hz"] and left["sha"] == right["sha"], "Mismatched trial")
        a, b = values(left), values(right)
        ratios.append({k: 100 * (b[k] / a[k] - 1) for k in METRICS})
    whole = {}
    for key in METRICS:
        series = [v[key] for v in ratios]
        groups = [[v for v, r in zip(series, ordered, strict=True) if r[1] == x] for x in (True, False)]
        require([len(s) for s in groups] == [PAIRS // 2] * 2, "Unbalanced presentation")
        whole[key] = {
            "median": st.median(series),
            "q": fb.quartiles(series),
            "first": [st.median(g) for g in groups],
            "shorter": sum(k < 0 for k in series),
        }
    baseline, candidate = [r31.stats([x[i] for x in ordered], case[1]) for i in (2, 3)]
    worse = sum(b > a for a, b in zip(baseline["by_run"], candidate["by_run"], strict=True))
    return {
        "case": list(case),
        "arm": arm,
        "baseline": baseline,
        "candidate": candidate,
        "changes": whole,
        "over_increase": worse,
        "warning": worse > PAIRS // 2 and candidate["late"] > baseline["late"],
    }


def screen(rows):
    def standard(arm):
        return [r["changes"]["cycles"]["median"] for r in rows if r["arm"] == arm and r["case"][2] < 2]

    checks = {}
    for name in ARMS:
        main = standard(name)
        require(len(main) == 12, "Expected twelve primary comparisons")
        all_cases = [x for x in rows if x["arm"] == name]
        worst = {m: max(x["changes"][m]["median"] for x in all_cases) for m in METRICS if m != "us"}
        median = st.median(main)
        improved = sum(x < 0 for x in main)
        warns = [r["case"] for r in all_cases if r["warning"]]
        slower = [r["case"] for r in all_cases if r["changes"]["us"]["median"] > 3.0]
        sequence = [
            r["case"]
            for r in all_cases
            if min(r["changes"]["cycles"]["first"]) < 0 < max(r["changes"]["cycles"]["first"])
        ]
        possible = (
            improved >= 10
            and median <= -2
            and median < st.median(standard("self"))
            and max(worst.values()) <= 3
        )
        checks[name] = {
            "shorter": improved,
            "cycles": median,
            "max_increase": worst,
            "numerical_screen": possible,
            "slower_time": slower,
            "investigate_deadlines": warns,
            "sign_by_order": sequence,
        }
    return checks


def read(root, path):
    end = json.loads((path / "done.json").read_bytes())
    require(
        end["plan"] == ledger.digest(path / "plan.json")
        and end["output"] == ledger.digest(path / "runs.jsonl"),
        "Changed timing file",
    )
    plan = json.loads((path / "plan.json").read_bytes())
    start = plan["setup"]
    require(start == info(root), "Changed timing protocol")
    pcm = signals(root)
    clock = set()
    grid = defaultdict(list)
    with (path / "runs.jsonl").open(encoding="utf8") as f:
        for seq, job in enumerate(start["jobs"]):
            case, arm, order = tuple(job["case"]), job["arm"], job["order"]
            pair = {}
            for label in order:
                r = pair[label] = json.loads(next(f))
                require(
                    r["number"] == seq
                    and r["label"] == label
                    and r["sha"] == pcm[case]
                    and r["exe"] == start["inputs"][subject(label)]["binaries"]["full"]
                    and r["hz"] > 0
                    and len(r["raw"]) == COUNT
                    and all(len(x) == 2 * len(fb.METRICS) and min(x) >= 0 for x in r["raw"]),
                    "Changed pair or duration",
                )
                clock.add(r["hz"])
            grid[case, arm].append((job["index"], order[0] == "base", pair["base"], pair[arm]))
        require(next(f, None) is None and len(clock) == 1, "Changed clock or number of pairs")
    rows = [compare(c, a, grid[c, a]) for a in ARMS for c in fb.cases()]
    launches = len(start["jobs"]) * 2
    return {
        "id": "R41",
        "setup": {k: v for k, v in start.items() if k != "jobs"},
        "host": plan["host"],
        "started": plan["started"],
        "finish": end,
        "launches": launches,
        "attempts": launches * COUNT,
        "cases": rows,
        "screen": screen(rows),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("target", type=Path)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--exclusive", action="store_true", help="Record only when no other experiment is running"
    )
    action.add_argument("--out", type=Path)
    a = p.parse_args()
    if a.exclusive:
        run(a.root, a.target)
    else:
        data = read(a.root, a.target)
        ledger.write_new(a.out, data)
        print(data["screen"])
