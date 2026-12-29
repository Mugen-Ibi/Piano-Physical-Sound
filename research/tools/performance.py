"""Compare two isolated builds of research/benchmarks/performance.cpp on Windows, without an audio device."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import statistics as st
import subprocess
import tempfile


def scenarios():
    for rate in (44100, 48000, 96000):
        yield "init", rate, 1, 0, 32
    for mode, voices in (("chord", 0), ("chord", 1), ("chord", 8), ("chord", 32),
                         ("chord", 88), ("moving", 8), ("wet", 8)):
        yield mode, 48000, 64, voices, 1536
    for block in (32, 192):
        yield "moving", 48000, block, 8, 98304 // block
    for rate in (44100, 96000):
        yield "moving", rate, 64, 8, 1536
        yield "chord", rate, 64, 88, 1024
    for block in (32, 192):
        yield "chord", 96000, block, 88, 98304 // block
    for mode in ("sse", "avx"):
        for voices in (8, 88):
            yield mode, 48000, 64, voices, 1024
    for rate in (48000, 96000):
        yield "plate", rate, 64, 0, 8192


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values, fraction):
    return st.median(values) if fraction == .5 else sorted(values)[math.ceil(len(values) * fraction) - 1]


def profile(exe, case, raw):
    mode, rate, size, _, blocks = case
    args = [str(exe), *map(str, case), str(raw)]
    lines = subprocess.check_output(args).splitlines()
    hz, cpu100, allocs = map(int, lines[0].split())
    if len(lines) != blocks + 1:
        raise ValueError(args)
    wall, cycles = zip(*(map(int, line.split()) for line in lines[1:]))
    us = [x * 1e6 / hz for x in wall]
    result = {"new_calls": allocs, "thread_ms": cpu100 / 10000,
              "first_cycles": cycles[0], "first_us": us[0]}
    # Exclude the first construction or the first 0.3 seconds of audio
    # from the steady-state distribution. Whole-run metrics keep every callback.
    first = 1 if mode == "init" else math.ceil(.3 * rate / size)
    if mode != "init":
        budget = 1e6 * size / rate
        result.update(thread_pct=cpu100 * 10 / (budget * blocks), over_budget=sum(t > budget for t in us),
                      all_mean_cycles=st.mean(cycles), all_max_us=max(us), all_max_cycles=max(cycles))
    for values, name in ((cycles[first:], "cycles"), (us[first:], "us")):
        result["mean_" + name] = st.mean(values)
        for p in (50, 95, 99):
            result[f"p{p}_" + name] = percentile(values, p / 100)
    if mode == "plate":
        result["tail_mean_cycles"] = st.mean(c for j, c in enumerate(cycles, 1)
                                              if j > first and j * size % 1024 == 0)
        result["other_mean_cycles"] = st.mean(c for j, c in enumerate(cycles, 1)
                                               if j > first and j * size % 1024)
    return result, digest(raw)


def summarize(case, pair, repeats, rng, raw):
    hashes = set()
    runs = {k: [] for k in pair}
    order = []
    for i in range(repeats):
        if i % 2 == 0:
            order = list(pair)
            rng.shuffle(order)
        else:
            order.reverse()
        for name in order:
            sample, signature = profile(pair[name], case, raw)
            hashes.add(signature)
            runs[name].append(sample)
    if len(hashes) != 1:
        raise ValueError(f"Non-determinism or signal mismatch: {case}")
    result = {"case": case, "sha256": hashes.pop()}
    for name, data in runs.items():
        stats = {k: round(st.median(x[k] for x in data), 3) for k in data[0]}
        if case[0] != "init":
            stats.update(total_over_budget=sum(x["over_budget"] for x in data),
                         worst_us=round(max(x["all_max_us"] for x in data), 3),
                         worst_cycles=max(x["all_max_cycles"] for x in data),
                         pooled_thread_pct=round(st.mean(x["thread_pct"] for x in data), 3))
        result[name] = stats
    for metric in ("mean_cycles", "p99_cycles", "first_cycles"):
        changes = [100 * (b[metric] / a[metric] - 1) for a, b in zip(runs["base"], runs["candidate"])]
        result[metric + "_delta_pct"] = [round(percentile(changes, q), 2) for q in (.25, .5, .75)]
    return result


def equivalence(pair, raw):
    # Raw stereo float32, no WAV quantization. 59,520 frames is divisible
    # by 31, 64 and 192. Events are sample-timed inside each block.
    rows = []
    for mode, voices in (("moving", 8), ("chord", 88), ("wet", 8)):
        for rate in (44100, 48000, 96000):
            hashes = set()
            for block in (31, 64, 192):
                case = (mode, rate, block, voices, 59520 // block)
                for exe in pair.values():
                    _, signature = profile(exe, case, raw)
                    hashes.add(signature)
            if len(hashes) != 1:
                raise ValueError(f"Block or build dependent: {mode} {rate} {hashes}")
            rows.append({"mode": mode, "voices": voices, "rate": rate, "sha256": hashes.pop()})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--repeats", type=int, default=12)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--follow-up", action="store_true", help="Repeat only the 48 kHz moving and 88-key cases")
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("Use at least two repeats")
    pair = {"base": args.base.resolve(), "candidate": args.candidate.resolve()}
    seed = 702 if args.follow_up else 701
    rng = random.Random(seed)
    data = {"seed": seed, "repeats": 0 if args.check_only else args.repeats,
            "exe_sha256": {k: digest(p) for k, p in pair.items()},
            "case_fields": ["mode", "rate", "frames_per_call", "keys", "calls"],
            "summary": "medians across runs except totals, worst, pooled and paired delta [p25,p50,p75]",
            "profiles": []}
    with tempfile.TemporaryDirectory(dir=args.output.resolve().parent) as folder:
        raw = Path(folder) / "signal.bin"
        if not args.check_only:
            cases = (("chord", 48000, 64, 88, 1536), ("moving", 48000, 64, 8, 1536)) if args.follow_up else scenarios()
            for case in cases:
                row = summarize(case, pair, args.repeats, rng, raw)
                print(case, row["mean_cycles_delta_pct"], row["p99_cycles_delta_pct"], flush=True)
                data["profiles"].append(row)
        if not args.follow_up:
            data["equivalence"] = equivalence(pair, raw)
    args.output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
