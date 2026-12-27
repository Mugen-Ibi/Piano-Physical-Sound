"""Descriptive key-cluster intervals for reversed development choices. Never a stopping rule."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np


def label(row):
    if row["mode"] == "D":
        return "hit" if row["answer"] == row["key"] else "miss"
    if row["mode"] == "F":
        return row["answer"]
    if row["answer"] == "S":
        return "S"
    return "candidate" if row["answer"] == row["second"] else "parent"


def report(path, seed=4907):
    data = [json.loads(s) for s in path.read_bytes().splitlines()]
    valid = {r["session"] for r in data if r["valid"]}
    for session in sorted({r["session"] for r in data}):
        questions = [r for r in data if r["session"] == session]
        if session in valid and not all(
            r["valid"] and (r["kind"] == "primary" or r["answer"] == r["key"]) for r in questions
        ):
            raise ValueError("Control")
        print(
            session,
            "valid" if session in valid else "exclude",
            dict(Counter(label(r) for r in questions if r["kind"] == "primary")),
        )
    trials = [r for r in data if r["kind"] == "primary" and r["session"] in valid]
    if not trials:
        return
    observations = defaultdict(list)
    keys = defaultdict(list)
    for r in trials:
        observations[r["id"]].append(r)
        keys[int(r["midi"] if "midi" in r else r["id"].split("_M")[-1])].append(label(r))
    mode = trials[0]["mode"]
    for rows in observations.values():
        if not (
            len(rows) == len(valid) == len({r["session"] for r in rows}) == len({r["second"] for r in rows})
        ):
            raise ValueError("Order or count")
        if mode == "D" and len({r["key"] for r in rows}) != 1:
            raise ValueError("X identity did not change")
    pair = Counter(tuple(sorted(map(label, rows))) for rows in observations.values())
    print(
        mode, len(keys), len(observations), len(trials), dict(pair), dict(Counter(r["answer"] for r in trials))
    )
    cols = {"D": ("hit", "miss"), "F": ("D", "S")}.get(mode, ("candidate", "parent", "S"))
    grouped = np.array([[keys[k].count(c) for c in cols] for k in sorted(keys)])
    draw = np.random.default_rng(seed).integers(len(keys), size=(20000, len(keys)))
    sample = grouped[draw].sum(1)
    percent = sample / sample.sum(1, keepdims=True) * 100
    for i, c in enumerate(cols):
        print(c, grouped.sum(0)[i], np.percentile(percent[:, i], [2.5, 97.5]).round(1))
    if mode in ("B", "C"):
        print("net pp", np.percentile(percent[:, 0] - percent[:, 1], [2.5, 97.5]).round(1))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("file", nargs="+", type=Path)
    for f in args.parse_args().file:
        report(f)
