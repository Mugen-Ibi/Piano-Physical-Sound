"""R41g. Audit the first divergent pow per Windows-generated R41f input."""

import argparse
import hashlib
import json
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from statistics import median
from struct import Struct

from reference import evaluate, replay, require

HERE = Path(__file__).resolve().parent
FP = HERE.parents[3] / "artifacts/rd07/fp41"
SOURCE = FP / "inputs/cross2"
OUTPUT = FP / "power"
PLAN = "c2dfc1c7c805b03f03b322f91a5cbdfe46c829451d31e270ac80c414ff270b54"
REPORT = "31119af850385d882f53b2f6520a6c598c953a187e325cfdd6c9a27d9bdd9613"
HOSTS = ("win", "linux")
GROUPS = ["boundary"] * 4 + ["initial_zero", "threshold"] + ["ordinary"] * 10
N = 1_000_000


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def streams(report):
    for host, kind, layout in (("win", "generate", "<7I"), ("win", "solve", "<18I"), ("linux", "solve", "<18I")):
        fmt = Struct(layout)
        blob = (SOURCE / host / kind / "win-sse2.bin").read_bytes()
        entries = report["logs"][host][kind]["entries"]
        require(len(blob) == fmt.size * N, "wrong length")
        require(digest(blob) == entries["win-sse2"]["output"] == entries["win-avx2"]["output"], "stream drift")
        yield fmt.iter_unpack(blob)


def first(a, b):
    for i in range(max(a[2], b[2])):
        require(i < min(a[2], b[2]) and a[4 + i] == b[4 + i], "unequal arguments before return difference")
        if a[11 + i] != b[11 + i]:
            return i
    require(a[:4] == b[:4], "unexplained result")
    return None


def bits(values):
    return [f"{b:08x}" for b in values]


def pair(flags):
    return {(False, False): "neither", (True, False): "win", (False, True): "linux", (True, True): "both"}[flags]


def examine(index, inputs, a, b, i):
    records = (a, b)
    stops = [replay(inputs, row) for row in records]
    returns = [row[11 + i] for row in records]
    loads = [row[0] for row in records]
    args = (inputs, a[4 + i], returns, loads)
    check = evaluate(*args, 64)
    result = evaluate(*args, 100)
    require(check == result, ("precision disagreement", index, check, result))
    return {
        "index": index, "rate": [44100, 48000, 88200, 96000][index // 250000],
        "branch": index % 16, "group": GROUPS[index % 16], "step": i + 1,
        "inputs": bits(inputs), "base": bits([a[4 + i]])[0], "returns": bits(returns),
        "gap_words": abs(returns[0] - returns[1]), "loads": bits(loads),
        "iterations": [a[2], b[2]], "stalls": [a[3], b[3]], "stop": stops,
        "seven": pair((a[2] == 7, b[2] == 7)), "cutoff": pair(tuple(s == "cutoff" for s in stops)),
        "changed": a[:4] != b[:4], "load_changed": a[0] != b[0], **result,
    }


def scan(report):
    rows = []
    for index, (inputs, a, b) in enumerate(zip(*streams(report), strict=True)):
        i = first(a, b)
        if i is not None:
            rows.append(examine(index, inputs, a, b, i))
    known = report["measurements"]["sse2"]["powers"]["win"]["stages"]
    for stage in known:
        subset = [r for r in rows if r["step"] == stage["step"]]
        require(len(subset) == stage["first_different"]["total"], "stage count")
        require(sum(r["changed"] for r in subset) == stage["changed_result"], "stage result")
        counts = Counter(r["branch"] for r in subset)
        require([counts[i] for i in range(16)] == stage["first_different"]["branch"], "branch count")
    require(len(rows) == 1510 and sum(r["changed"] for r in rows) == 255
            and sum(r["load_changed"] for r in rows) == 206, "R41f mismatch")
    return rows


def distribution(rows, column):
    values = [abs(D(x)) for x in column]
    return {"median": str(median(values)), "max": str(max(values)),
            "max_index": rows[values.index(max(values))]["index"]}


def summarize(rows):
    result = {"n": len(rows)}
    if not rows:
        return result
    result.update({
        "changed": sum(r["changed"] for r in rows),
        "load_changed": sum(r["load_changed"] for r in rows),
        "saturated": sum(r["saturated"] for r in rows),
        "gap_words": Counter(r["gap_words"] for r in rows),
        "min_margin_ulp": str(min(D(r["midpoint_ulp"]) for r in rows)),
        "seven": Counter(r["seven"] for r in rows),
        "cutoff": Counter(r["cutoff"] for r in rows),
        "stops": Counter("/".join(r["stop"]) for r in rows),
        "delta_N": distribution(rows, (r["delta_N"] for r in rows)),
        "nearest_count": {h: sum(r["returns"][i] == r["nearest"] for r in rows) for i, h in enumerate(HOSTS)},
        "pow_to_force": Counter(r["power_ulp_closer"] + "/" + r["force_error_N_closer"] for r in rows),
    })
    for field in ("power_ulp", "raw_N", "projected_N", "force_error_N"):
        result[field] = {"closer": Counter(r[field + "_closer"] for r in rows)}
        for i, host in enumerate(HOSTS):
            result[field][host] = distribution(rows, (r[field][i] for r in rows))
    return result


def breakdown(rows):
    out = {"all": summarize(rows)}
    for key, labels in (("group", sorted(set(GROUPS))), ("seven", ["neither", "both", *HOSTS]),
                        ("cutoff", ["neither", "both", *HOSTS]), ("branch", range(16)), ("step", range(1, 8))):
        for value in labels:
            out[f"{key}_{value}"] = summarize([r for r in rows if r[key] == value])
    for group in sorted(set(GROUPS)):
        for cut in (True, False):
            out[f"{group}_cut_{cut}"] = summarize(
                [r for r in rows if r["group"] == group and (r["cutoff"] != "neither") == cut])
    return out


def encode(obj, indent=None):
    return (json.dumps(obj, sort_keys=True, indent=indent, allow_nan=False) + "\n").encode()


def audit():
    require(digest((HERE / "plan.md").read_bytes()) == PLAN, "plan drift")
    source = (SOURCE / "report.json").read_bytes()
    require(digest(source) == REPORT, "unexpected R41f report")
    rows = scan(json.loads(source))
    details = b"".join(encode(r) for r in rows)
    result = {
        "id": "R41g", "plan": PLAN, "source": REPORT, "rows_sha256": digest(details),
        "solver_order": HOSTS, "precisions": [64, 100], "population": N,
        "selected": breakdown(rows),
        "changed": breakdown([r for r in rows if r["changed"]]),
        "loads": breakdown([r for r in rows if r["load_changed"]]),
    }
    return {"rows.jsonl": details, "summary.json": encode(result, indent=2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    output = audit()
    if not args.verify:
        OUTPUT.mkdir(exist_ok=False)
    for name, data in output.items():
        path = OUTPUT / name
        if not args.verify:
            with path.open("xb") as file:
                file.write(data)
        require(path.read_bytes() == data, f"{name} differs")
        print(digest(data), name)


if __name__ == "__main__":
    main()
