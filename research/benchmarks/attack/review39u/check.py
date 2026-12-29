"""Read-only, standard-library reconstruction of the completed R39u trial."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import file_digest
import json
from pathlib import Path
from statistics import median
from struct import Struct

ROOT = Path(__file__).resolve().parents[4]
CAPTURE = ROOT / "artifacts/rd07/relocation39/final"
ARMS = ("original", "archive", "order", "pad", "self")
SAMPLE = Struct("<QQ")
N = 90_000


def check(ok, context):
    if not ok:
        raise ValueError(context)


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def validate():
    done = json.loads((CAPTURE / "done.json").read_bytes())
    files = ("plan.json", "runs.jsonl", "samples.bin")
    check(done["files"] == {k: digest(CAPTURE / k) for k in files}, "capture digests")
    info = json.loads((CAPTURE / "plan.json").read_bytes())
    p = info["protocol"]
    for src in ("docs/rd07/link-trial-plan.md", "research/benchmarks/attack/relocation/trial.py"):
        check(digest(ROOT / src) == p["scripts"][Path(src).name], src)
    check(p["case"] == ["repeat", 96000, 64, 88, N, 0] and p["seed"] == 3959, "case")
    check((p["hz"], p["msvc"], p["backend"]) == (10000000, 195237032, "avx2"), "build")
    exe = p["binaries"]
    check(exe["self"]["A"] == exe["self"]["B"] == exe["original"]["A"], "self")
    check(exe["order"]["B"]["sha256"] == exe["pad"]["B"]["sha256"] and
          exe["order"]["B"]["path"] != exe["pad"]["B"]["path"], "B control")
    rows = [json.loads(line) for line in (CAPTURE / "runs.jsonl").read_bytes().splitlines()]
    check(len(rows) == 120 and len(p["jobs"]) == 60, "launch count")
    last = datetime.fromisoformat(info["started"])
    directions, sequence = [], []
    for i, row in enumerate(rows):
        job = p["jobs"][i // 2]
        arm, side = job["arm"], row["side"]
        if i % 10 == 0:
            directions.append(job["order"])
            sequence.append([])
        check(job["round"] == i // 10 and job["order"] == directions[-1] and
              job["order"] in ("AB", "BA") and side == job["order"][i % 2], i)
        sequence[-1].append((arm, side))
        check(row["index"] == i // 2 and row["offset"] == i * (N + 1024) * SAMPLE.size, i)
        check(row["exe"] == exe[arm][side]["sha256"] and
              all(row[k] == p[k] for k in ("input", "pcm")), i)
        m = row["meta"]
        check(all(m[k] == p[k] for k in ("backend", "msvc", "hz")) and
              m["playback"] == [0, 0, 0] and 0 < m["peak"] <= .992, i)
        end = datetime.fromisoformat(row["ended"])
        check(last <= datetime.fromisoformat(row["started"]) <= end, i)
        last = end
    check(last <= datetime.fromisoformat(done["ended"]), "finish")
    check(Counter(directions[::2]) == {"AB": 3, "BA": 3}, "block starts")
    for i in range(0, 12, 2):
        check(sequence[i] == sequence[i+1][::-1], "launch reversal")
    for direction in ("AB", "BA"):
        positions = [[a for a, s in seq if s == "A"] for seq, d in
                     zip(sequence, directions) if d == direction]
        for group in positions + list(zip(*positions)):
            check(set(group) == set(ARMS), "arm coverage")
    return info, done, directions, sequence


def window(i):
    # 48,000 frames per repeat. On and off are shifted by 127 frames.
    repeat, pos = divmod(i, 750)
    if pos == 1:
        label = "strike" if repeat else "first"
    elif 2 <= pos <= 5:
        label = f"post{pos-1}"
    elif 6 <= pos <= 16:
        label = "post5_15"
    elif pos == (36000 + 127) // 64:
        label = "release"
    else:
        label = "other"
    return label + ("_edge" if i % 16 == 15 else "")


def read_launch(f):
    data = f.read(SAMPLE.size * N)
    empty_size = SAMPLE.size * 1024
    check(len(data) == SAMPLE.size * N and len(f.read(empty_size)) == empty_size, "sample length")
    ticks, cycles = zip(*SAMPLE.iter_unpack(data))
    late = {i for i, t in enumerate(ticks) if t >= 6667}
    metrics = dict(misses=len(late))
    for unit, values, divisor in (("us", ticks, 10), ("cycles", cycles, 1)):
        warm = values[450:]
        metrics[f"warm_mean_{unit}"] = round(sum(warm) / (len(warm) * divisor), 3)
        metrics[f"warm_p99_{unit}"] = sorted(warm)[(99 * len(warm) + 99) // 100 - 1] / divisor
    return late, metrics


def differences(row):
    delta = {k: b-a for k, (a, b) in row.items()}
    for left, right in (("original", "pad"), ("original", "archive"),
                        ("archive", "order"), ("order", "pad")):
        delta[f"{left}_minus_{right}"] = delta[left] - delta[right]
    for i, side in enumerate("AB"):
        delta[f"pad{side}_minus_order{side}"] = row["pad"][i] - row["order"][i]
    check(delta["order_minus_pad"] == delta["padA_minus_orderA"] - delta["padB_minus_orderB"],
          "control decomposition")
    return delta


def summarize(v):
    return dict(values=v, total=sum(v), mean=sum(v)/len(v), median=median(v),
                positive=sum(x > 0 for x in v), negative=sum(x < 0 for x in v))


def compute(sequence, directions):
    labels = [window(i) for i in range(N)]
    sizes = Counter(labels)
    rounds, bursts = [], []
    cells = {k: [] for k in ARMS}
    metrics = {k: [] for k in ARMS}
    with (CAPTURE / "samples.bin").open("rb") as f:
        for r, seq in enumerate(sequence):
            late = {}
            row = {}
            for arm, side in seq:
                missed, m = read_launch(f)
                late[arm, side] = missed
                if len(metrics[arm]) == r:
                    metrics[arm].append({})
                metrics[arm][r][side] = m
            for arm in ARMS:
                a, b = late[arm, "A"], late[arm, "B"]
                row[arm] = [len(a), len(b)]
                bins = [Counter(labels[i] for i in indices) for indices in (a-b, b-a, a & b)]
                table = {}
                for k, n in sizes.items():
                    counts = [c[k] for c in bins]
                    table[k] = [n - sum(counts), *counts]
                cells[arm].append(table)
            rounds.append(row)
            for (arm, side), missed in late.items():
                for start in sorted(i for i in missed if i-1 not in missed):
                    stop = start + 1
                    while stop in missed:
                        stop += 1
                    if stop - start >= 10:
                        span = set(range(start, stop))
                        same = {k: [len(span & late[k, s]) for s in "AB"] for k in ARMS}
                        bursts.append((r+1, arm, side, start, stop, Counter(labels[i] for i in span),
                                       same, differences(same)["original_minus_pad"]))
        check(not f.read(1), "trailing data")
    deltas = list(map(differences, rounds))
    summaries = {}
    for k in deltas[0]:
        v = [d[k] for d in deltas]
        summaries[k] = {d: summarize([x for x, o in zip(v, directions) if o == d])
                        for d in ("AB", "BA")}
        summaries[k].update(all=summarize(v), mirror_mean=summarize(
            [(v[i]+v[i+1])/2 for i in range(0, 12, 2)]))
    return rounds, summaries, cells, metrics, bursts


def changes(pairs):
    return {field: [100 * (pair["B"][field] / pair["A"][field] - 1) for pair in pairs]
            for field in pairs[0]["A"] if field != "misses"}


def compare(info, done, rounds, summaries, cells, metrics):
    official = json.loads(CAPTURE.with_suffix(".json").read_bytes())
    check(official["plan"] == info and official["done"] == done, "official provenance")
    check(official["rounds"] == rounds and official["deadlines"] == summaries, "contrasts")
    check(official["window_fields"][:4] == ["neither", "base_only", "other_only", "both"], "fields")
    for arm in ARMS:
        result = official["results"][arm]
        total = [sum(row[arm][i] for row in rounds) for i in (0, 1)]
        check(result["misses"] == total, (arm, "totals"))
        for k, values in changes(metrics[arm]).items():
            change = result["changes"][k]
            check(change["paired"] == values and change["median"] == median(values), (arm, k))
        for r, table in enumerate(result["per_round"]):
            check({k: v[:4] for k, v in table.items()} == cells[arm][r], (arm, r, "windows"))
        check(len(result["per_round"]) == 12, arm)
        for r, pair in enumerate(metrics[arm]):
            for i, side in enumerate("AB"):
                recorded = result["trials"][r][i]["metrics"]
                check(all(recorded[k] == x for k, x in pair[side].items()), (arm, r, side))
    print("Matched official provenance, rounds, contrasts, window counts and warm metrics.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", action="store_true", help="also check final.json after computing")
    args = parser.parse_args()
    info, done, directions, sequence = validate()
    rounds, summaries, cells, metrics, bursts = compute(sequence, directions)
    print("directions", directions)
    for k, s in summaries.items():
        print(k, s["all"], "AB/BA (total, median)", [(s[d]["total"], s[d]["median"])
              for d in ("AB", "BA")], "mirror", s["mirror_mean"]["values"], s["mirror_mean"]["median"])
    for k in ARMS:
        print(k, "A/B", [sum(row[k][i] for row in rounds) for i in (0, 1)], "median %", {
            field: round(median(v), 4) for field, v in changes(metrics[k]).items()})
    print("A only, B only, both by arm", ARMS)
    for label in cells["original"][0]:
        counts = {k: [sum(t[label][i] for t in cells[k]) for i in (1, 2, 3)] for k in ARMS}
        delta = differences({k: v[:2] for k, v in counts.items()})
        print(label, *counts.values(), "D", delta["original_minus_pad"])
    print("Exploratory streaks >= 10 (round, arm, side, [start, stop), windows, A/B, D)")
    for burst in bursts:
        print(burst)
    if args.compare:
        compare(info, done, rounds, summaries, cells, metrics)


if __name__ == "__main__":
    main()
