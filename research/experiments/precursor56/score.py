"""Inspect balanced orders and paired changes by physical key, never by trial count."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from .listen import WINDOWS, require


def group(rows):
    return {(r["window"], r["id"], r["order"]): r for r in rows}


def measure(path):
    records = [json.loads(a) for a in path.read_bytes().splitlines()]
    valid = {x["session"] for x in records if x["valid"]}
    print("excluded", {x["session"] for x in records} - valid)
    checks = [x for x in records if x["kind"] == "softCheck" and x["valid"]]
    for tag in ("-18", "-36", "-54", "None"):
        z = [x for x in checks if x["id"] == tag]
        print(tag, sum(x["correct"] for x in z), len(z), Counter(x["answer"] for x in z))
    trials = [x for x in records if x["kind"] == "primary"]
    require(len(trials) == len(group(trials)) == 256, "Incomplete experiment")
    entries = group(trials)
    for x in trials:
        alt = entries[x["window"], x["id"], 1 - x["order"]]
        require(x["key"] != alt["key"] and x["midi"] == alt["midi"], "Reversal")
    stimuli = sorted({r["id"] for r in trials})
    keys = sorted({r["midi"] for r in trials})
    require(len(stimuli) == 32 and len(keys) == 16, "Strata")

    # Equal number of physical keys in each draw. Only available pairs for the contrast.
    def draw(items):
        pairs = np.asarray(items, dtype=float)
        if not len(pairs):
            return "missing"
        labels = np.unique(pairs[:, 0])
        values = [pairs[pairs[:, 0] == k, 1] for k in labels]
        obs = np.array([[v.sum(), len(v)] for v in values])
        sample = np.random.default_rng(5601).integers(len(labels), size=(20000, len(labels)))
        boot = obs[sample].sum(1)
        return [
            len(labels),
            len(items),
            np.round(100 * np.r_[pairs[:, 1].mean(), np.quantile(boot[:, 0] / boot[:, 1], [0.025, 0.975])], 1),
        ]

    for window in WINDOWS:
        v = [x for x in trials if x["valid"] and x["window"] == window]
        wins = Counter((x["id"][0], x["order"]) for x in v if x["correct"])
        pairs = Counter(
            sum(y["correct"] for y in v if y["id"] == s) for s in stimuli if sum(y["id"] == s for y in v) == 2
        )
        print(
            window,
            draw([(x["midi"], x["correct"]) for x in v]),
            dict(wins),
            dict(pairs),
            dict(Counter(x["answer"] for x in v)),
            dict(Counter(x["confidence"] for x in v)),
        )
    for u, v in (("before", "bed"), ("both", "after")):
        pairs = []
        for label in stimuli:
            for i in (0, 1):
                x = entries[u, label, i]
                y = entries[v, label, i]
                if x["valid"] and y["valid"]:
                    pairs.append((x["midi"], int(x["correct"]) - int(y["correct"]), i, label[0]))
        print(u, v, draw([(k, d) for k, d, _, _ in pairs]), Counter((o, c, d) for _, d, o, c in pairs))


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
