"""Compare two F1 action builds using synthetic events only. See docs/rd07/fastaction.md."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics as st
import subprocess
import tempfile

RATES = (44100, 48000, 50003, 96000)
BLOCKS = (31, 64, 192)
EVENTS = ("press", "release", "landing")


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def run(exe, mode, rate, block, keys, trials, raw):
    lines = subprocess.check_output([str(exe), mode, str(rate), str(block), str(keys),
                                     str(trials), str(raw)]).splitlines()
    hz, calls, total, first, frames = map(int, lines[0].split())
    if raw.stat().st_size != frames * 8 or len(lines) != 1 + (trials if mode == "measure" else 0):
        raise ValueError(f"Unexpected probe output from {exe}")
    samples = [tuple(map(int, line.split())) for line in lines[1:]]
    return ({"calls": calls, "requested_bytes": total, "first_request_bytes": first},
            frames, hz, samples)


def check(pair, raw, rates):
    rows = []
    for rate in rates:
        reference = None
        allocations = {}
        for name, exe in pair.items():
            for block in BLOCKS:
                alloc, frames, _, _ = run(exe, "verify", rate, block, 88, 1, raw)
                if allocations.setdefault(name, alloc) != alloc:
                    raise ValueError("Inconsistent construction requests")
                data = raw.read_bytes()
                if reference is None:
                    reference = data
                elif reference != data:
                    i = next((i for i, (a, b) in enumerate(zip(reference, data)) if a != b),
                             min(len(reference), len(data)))
                    raise ValueError(f"First mismatch: {name} rate={rate} block={block} frame={i // 8}")
        rows.append({"rate": rate, "frames": frames, "blocks": BLOCKS,
                     "sha256": digest(raw), "construction_new": allocations})
        print("verified", rate, frames, flush=True)
    return rows


def cases(pilot):
    for block in (1, 64):
        yield 48000, block, 88
    if pilot:
        return
    for keys in (8, 32):
        for block in (1, 64):
            yield 48000, block, keys
    for rate in (44100, 96000):
        for block in (1, 64):
            yield rate, block, 88
    for rate in (48000, 96000):
        for block in (32, 192):
            yield rate, block, 88


def summarize(series, metric):
    base, candidate = ([x[metric] for x in series[k]] for k in ("base", "candidate"))
    changes = [100 * (b / a - 1) for a, b in zip(base, candidate)]
    return {"base": round(st.median(base), 3), "candidate": round(st.median(candidate), 3),
            "delta_pct": [round(x, 2) for x in st.quantiles(changes, n=4, method="inclusive")]}


def compare(pair, raw, case, repeats, trials, rng):
    rate, block, keys = case
    series = {k: [] for k in pair}
    order = list(pair)
    hashes = set()
    for i in range(repeats):
        if i % 2:
            order.reverse()
        else:
            rng.shuffle(order)
        for name in order:
            _, frames, hz, samples = run(pair[name], "measure", rate, block, keys, trials, raw)
            hashes.add(digest(raw))
            result = {}
            for j, event in enumerate(EVENTS):
                result[event + "_first_cycles"] = samples[0][j]
                result[event + "_cycles"] = st.median(row[j] for row in samples[1:])
                result[event + "_us"] = st.median(row[j + 3] * 1e6 / hz for row in samples[1:])
                if block != 1:
                    result[event + "_over"] = sum(row[j + 3] * rate > block * hz for row in samples)
            series[name].append(result)
    if len(hashes) != 1:
        raise ValueError(f"Signal differs across runs for {case}")
    summary = {k: summarize(series, k) for k in series["base"][0] if not k.endswith("_over")}
    if block != 1:
        summary["total_over_budget"] = {
            name: {e: sum(row[e + "_over"] for row in runs) for e in EVENTS}
            for name, runs in series.items()}
    print(case, *(summary[e + "_cycles"]["delta_pct"] for e in EVENTS), flush=True)
    return {"rate": rate, "block": block, "keys": keys, "frames": frames,
            "sha256": hashes.pop(), **summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=12)
    parser.add_argument("--trials", type=int, default=13)
    parser.add_argument("--seed", type=int, default=1202)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.repeats < 2 or args.repeats % 2 or not 2 <= args.trials <= 128:
        parser.error("Use an even number of repeats >= 2 and 2 to 128 trials")
    pair = {"base": args.base.resolve(), "candidate": args.candidate.resolve()}
    rng = random.Random(args.seed)
    data = {"seed": args.seed, "repeats": 0 if args.check_only else args.repeats,
            "trials": args.trials, "exe_sha256": {k: digest(v) for k, v in pair.items()},
            "summary": "paired inclusive quartiles, process medians after first trial, totals include first",
            "profiles": []}
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as folder:
        raw = Path(folder) / "signal.bin"
        data["equivalence"] = check(pair, raw, (48000,) if args.pilot else RATES)
        if not args.check_only:
            for case in cases(args.pilot):
                data["profiles"].append(compare(pair, raw, case, args.repeats, args.trials, rng))
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
