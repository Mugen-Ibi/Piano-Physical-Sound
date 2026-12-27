"""Descriptive repeated-note listening, clustered by MIDI note number."""

import argparse
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from research.experiments.listening import proof

from . import listen

p = proof.p
SEED = 48002


def unit(k):
    dyn, pedal, num = k.split("_")
    note = int(num[1:])
    region = "bass" if note < 45 else "mid" if note < 76 else "high"
    return {"dynamic": dyn, "pedal": pedal, "midi": note, "region": region}


def bootstrap(values, stat, seed=SEED):
    if not values:
        return None
    clusters = defaultdict(list)
    for r in values:
        clusters[r["midi"]].append(stat(r))
    units = np.array([[sum(v), len(v)] for _, v in sorted(clusters.items())])
    pick = np.random.default_rng(seed).integers(len(units), size=(20000, len(units)))
    total = units[pick].sum(axis=1)
    return {
        "midi_clusters": len(units),
        "estimate": sum(stat(x) for x in values) / len(values),
        "cluster_percentile_95": np.quantile(total[:, 0] / total[:, 1], [0.025, 0.975]).tolist()
        if len(units) > 1
        else None,
    }


def count(rows):
    return {
        "correct": sum(int(x["correct"]) for x in rows),
        "trials": len(rows),
        "recordings": len({x["id"] for x in rows}),
        "A_chosen": sum(x["answer"] == "A" for x in rows),
        "A_real": sum(x["key"] == "A" for x in rows),
    }


def group(rows, field):
    result = {}
    for f in sorted({x[field] for x in rows}):
        part = [x for x in rows if x[field] == f]
        record = count(part)
        if field == "window":
            record["description"] = bootstrap(part, lambda r: int(r["correct"]))
        result[str(f)] = record
    return result


def aggregate(sessions):
    paired = defaultdict(dict)
    rows = []
    for code, d in sessions.items():
        obs = d["observations"]
        if not d["valid"]:
            continue
        primary = [x | unit(x["id"]) for x in obs if x["kind"] == "primary"]
        proof.require(
            d["controls"] == {"screen": [6, 6], "control": [2, 2]}
            and len(primary) == len({x["id"] for x in primary}) == 12
            and all(
                sum((x["window"], x["key"]) == (w, k) for x in primary) == 3 for w in listen.START for k in "AB"
            )
            and all(x["session"] == code for x in primary),
            "Unexpected panel",
        )
        for x in primary:
            by_window = paired[x["id"]]
            proof.require(x["window"] not in by_window, "Duplicate rating")
            by_window[x["window"]] = x
        rows += primary
    transitions = []
    for k, v in paired.items():
        if len(v) == 2:
            a, b = v["first"], v["last"]
            proof.require(a["key"] != b["key"] and a["session"] != b["session"], "Pairing")
            transitions.append({"id": k, "midi": a["midi"], "first": a["correct"], "last": b["correct"]})
    return {
        "all": count(rows),
        "bound": bootstrap(rows, lambda r: int(r["correct"])),
        "groups": {
            key: group(rows, key)
            for key in ("window", "session", "dynamic", "region", "pedal", "key", "confidence")
        },
        "transition_counts": [
            sum((r["first"], r["last"]) == (a, b) for r in transitions)
            for a, b in [(1, 1), (1, 0), (0, 1), (0, 0)]
        ],
        "late_minus_first": bootstrap(transitions, lambda r: int(r["last"]) - int(r["first"])),
    }


def report(root, verify):
    sessions, identity = proof.score(root)
    summary = {
        "id": "R48b",
        "model": "gpt-6.3-astra",
        "purpose": "development only",
        "seed": SEED,
        "identity": identity,
        "analysis": p.digest(__file__),
        "sessions": {k: {"valid": s["valid"], "controls": s["controls"]} for k, s in sessions.items()},
        "scores": aggregate(sessions),
    }
    folder = root / "report"
    if not verify:
        folder.mkdir()
    rows = []
    for s in sessions.values():
        for x in s["observations"]:
            rows.append(
                {
                    field: x[field]
                    for field in (
                        "session",
                        "index",
                        "kind",
                        "id",
                        "sha256",
                        "key",
                        "answer",
                        "confidence",
                        "reason",
                        "correct",
                        "window",
                    )
                    if field in x
                }
            )
    raw = folder / "responses.jsonl"
    packed = "".join(
        json.dumps(r, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n" for r in rows
    ).encode()
    if not verify:
        with raw.open("xb") as f:
            f.write(packed)
    proof.require(raw.read_bytes() == packed, "Changed answers")
    summary["responses"] = p.digest(raw)
    path = folder / "scores.json"
    if not verify:
        p.write_new(path, summary)
    proof.require(proof.load(path) == summary, "Different summary")
    print(summary["sessions"])
    print(summary["scores"]["all"], summary["scores"]["bound"], summary["scores"]["groups"]["window"])
    print(p.digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report(args.root, args.verify)
