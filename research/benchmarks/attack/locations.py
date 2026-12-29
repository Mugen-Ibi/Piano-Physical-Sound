"""R39s. Attribute recorded R39q/r long deadline crossings to fixed input positions."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import linked as q
from a11 import FIELDS, partition

COUNTS = ["neither", "base_only", "other_only", "both"]
TOTALS = COUNTS + ["base_ticks", "other_ticks", "base_cycles", "other_cycles"]


def classify(case, seq):
    roles, boundary, strikes = partition(case, seq)
    # Keep A11's original onset and post1..4. Distinguish the rest of the
    # first 1024 frames from matchable note-offs and the subsequent sustain.
    for start in strikes:
        for j in range(start + 5, start + 16):
            q.require(j < len(roles) and roles[j] == "other", "Non-isolated strike")
            roles[j] = "post5_15"
    return roles, boundary


def cross(case, hz, roles, boundary, base, other):
    limit = case.block * hz
    table = defaultdict(lambda: [0] * len(TOTALS))
    for role, edge, (ticks0, cycles0), (ticks1, cycles1) in zip(roles, boundary, base, other, strict=True):
        cell = table[role + ("_edge" if edge else "")]
        cell[int(ticks0 * case.rate > limit) + 2 * int(ticks1 * case.rate > limit)] += 1
        cell[4] += ticks0
        cell[5] += ticks1
        cell[6] += cycles0
        cell[7] += cycles1
    q.require(sum(sum(c[:4]) for c in table.values()) == case.blocks, "Missing callbacks")
    return dict(table)


def pooled(tables):
    keys = sorted(set().union(*tables))
    return {k: [sum(t[k][j] for t in tables if k in t) for j in range(len(TOTALS))] for k in keys}


def account(table):
    return [sum(t[j] + t[3] for t in table.values()) for j in (1, 2)]


def collapse(table):
    folded = {}
    for key, values in table.items():
        role = key.removesuffix("_edge")
        q.require(role in (*FIELDS, "post5_15"), "Unknown category")
        if role in folded:
            folded[role] = [a + b for a, b in zip(values, folded[role], strict=True)]
        else:
            folded[role] = values.copy()
    return folded


def inspect(src, summary):
    plan = json.loads((src / "plan.json").read_bytes())
    done = json.loads((src / "done.json").read_bytes())
    original = plan.copy()
    assignments = original.pop("jobs")
    q.require(
        original == summary["plan"] and done == summary["done"] and done["files"] == q.confirm.checksums(src),
        "Different capture",
    )
    cases, hz = q.profiles("long"), summary["hz"]
    q.require(
        plan["test"] == "long"
        and plan["input"] == q.inputs("long")
        and plan["cases"] == {k: list(v) for k, v in cases.items()},
        "Changed workload",
    )
    classes = {k: classify(v, q.events(k, v)) for k, v in cases.items()}
    index = {(r["name"], r["backend"], r["other"]): r for r in summary["results"]}
    groups = defaultdict(list)
    with (src / "samples.bin").open("rb") as raw, (src / "runs.jsonl").open(encoding="utf8") as log:
        for i, job in enumerate(assignments):
            name, width, alt = key = (job["case"], job["backend"], job["other"])
            r, case, pair = index[key], cases[name], {}
            q.require(set(job["order"]) == {q.BASE, alt} and len(job["order"]) == 2, "Invalid order")
            for label in job["order"]:
                row = json.loads(next(log))
                m = row["meta"]
                actual = q.BASE if label == q.SAME else label
                q.require(
                    row["index"] == i
                    and row["label"] == label
                    and row["offset"] == raw.tell()
                    and row["pcm"] == r["digest"]
                    and row["score"] == plan["input"][name]
                    and row["exe"] == plan["builds"][actual]["executable"]
                    and m["hz"] == hz
                    and m["msvc"] == summary["msvc"]
                    and m["backend"] == width
                    and m["playback"] == [0, 0, 0],
                    "Mismatched sample range or metadata",
                )
                pair[label] = q.read_samples(raw, case.blocks)
                q.read_samples(raw, q.stats.EMPTY)
            cells = cross(case, hz, *classes[name], pair[q.BASE], pair[alt])
            groups[key].append({"index": i, "first": job["order"][0], "cells": cells, "misses": account(cells)})
        q.require(next(log, None) is None and not raw.read(1), "Extra data")
    q.require(len(index) == 8 and set(groups) == set(index), "Wrong groups")
    result = []
    for (name, width, alt), pairs in sorted(groups.items()):
        r = index[name, width, alt]
        full = pooled([p["cells"] for p in pairs])
        by_role = collapse(full)
        near = {k: by_role[k] for k in FIELDS[:6]}
        expected = [r[label]["misses_within_5"] for label in (q.BASE, alt)]
        q.require(
            len(pairs) == r["n"] == 4
            and sum(p["first"] == q.BASE for p in pairs) == 2
            and sum(p["misses"][0] < p["misses"][1] for p in pairs) == r["worse"]
            and account(full) == account(by_role) == r["misses"]
            and account(near) == expected,
            "Inconsistent totals, early windows or paired order",
        )
        result.append({"name": name, "backend": width, "other": alt, "totals": by_role, "pairs": pairs})
    q.require(done["files"] == q.confirm.checksums(src), "Input changed")
    return {"seed": plan["seed"], "files": done["files"], "hz": hz, "groups": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Capacity artifact root")
    parser.add_argument("out", type=Path)
    parser.add_argument("--evidence", type=Path, default=q.ROOT / "research/measurements/rd07")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    original = args.evidence / "r39-linked.json"
    repeat = args.evidence / "r39r-long.json"
    refs = {
        "r39q": json.loads(original.read_bytes())["batches"]["long"],
        "r39r": json.loads(repeat.read_bytes()),
    }
    rows = {}
    for tag, summary in refs.items():
        batch = rows[tag] = inspect(args.source / (tag + "-long"), summary)
        for r in batch["groups"]:
            print(
                tag,
                r["backend"],
                r["name"],
                r["other"],
                account(r["totals"]),
                {k: v[2] - v[1] for k, v in r["totals"].items()},
            )
    doc = {
        "id": "R39s",
        "exploratory": True,
        "sources": {
            p.name: q.build.digest(p)
            for p in (original, repeat, Path(__file__), Path(q.__file__), Path(partition.__code__.co_filename))
        },
        "columns": TOTALS,
        "batches": rows,
    }
    if args.verify:
        q.require(json.loads(args.out.read_bytes()) == doc, "Different analysis")
    else:
        q.save(args.out, doc)


if __name__ == "__main__":
    main()
