"""Keep a common source clock even if a treatment changes the detected onset."""

import random
from pathlib import Path

import numpy as np

from . import performances as m

h, p, require, choice, l = m.h, m.p, m.require, m.choice, m.l


def rows_for(root, suite, models):
    require(len(models) == len(set(models)) == 2 and models[0] == "control", "Expected parent pair")
    result = {n: m.selected(root, suite, n) for n in models}
    require(list(result["control"][0].values()) == h.panels()["r32"]["rows"], "Development reference")
    return result


def fixed(models, name, which, start, cut=l.crop):
    parent = models["control"][0][name]
    perf, wav, gesture = h.performance(parent)
    time = perf.notes[-1 if which == "last" else 0][0] + start
    a, b = parent["offsets_ms"]
    fs, x = h.m.fs.read(wav, seconds=9)
    ref = cut(x, fs, time + 0.001 * a)
    clips = []
    anchors = []
    for rows, batch, _ in models.values():
        row = rows[name]
        require(not row["flags"] and a == row["offsets_ms"][0], "Reference timing or flag")
        require(
            all(parent[k] == row[k] for k in ("midi", "real", "velocities", "keys", "id", "pedal")), "Match"
        )
        anchors.append(row["offsets_ms"][1])
        digest, y = batch.performance(*gesture)
        require(digest == row["synth"], "Wave changed")
        clips.append(cut(y, h.pcm.RATE, time + 0.001 * b))
    require(not np.array_equal(*clips), "Identical")
    return parent, anchors, ref, *clips


def pairs(root, out, seed, suite, candidate, mode, study, first, groups, scripts, cut=l.crop):
    rng = random.Random(seed)
    models = ("control", candidate)
    trials = rows_for(root, suite, models)
    ids = {k: x[2] for k, x in trials.items()}
    queues = {f"j{n}": [] for n in (first, first + 1)}
    clips = {}
    for window, start, names in groups:
        sides = choice.balanced(len(names), rng)
        targets = choice.balanced(len(names), rng)
        for name, side, key in zip(names, sides, targets, strict=True):
            require(name not in clips, "Duplicate")
            r, anchors, ref, x, y = fixed(trials, name, window, start, cut)
            summary = {
                "id": name,
                "kind": "primary",
                "midi": min(r["keys"]),
                "keys": r["keys"],
                "window": window,
                "anchor_ms": anchors,
            }
            clips[name] = {"differenceDb": float(10 * np.log10(np.mean((x - y) ** 2))), "anchor_ms": anchors}
            for j, q in enumerate(queues.values()):
                q.append(
                    choice.task(
                        mode, summary, side if j == 0 else choice.reverse(side), x, y, ref=ref, match=key
                    )
                )
    original, _ = l.split(list(trials["control"][0].values()))
    ref, x = l.pair(root / "dev" / "control", original["P_S1_M57"], "first")
    _, y = l.pair(root / "dev" / "control", original["F_S1_M105"], "first")
    for q, side in zip(queues.values(), choice.balanced(2, rng), strict=True):
        q.extend(choice.controls(mode, side, x, y, ref))
    require(ids == {k: m.selected(root, suite, k)[2] for k in models}, "Identity")
    inputs = [
        Path(__file__),
        Path(__file__).with_name("LONG.md"),
        m.__file__,
        l.__file__,
        h.__file__,
        l.ear.__file__,
        *scripts,
    ]
    choice.prepare(
        out, queues, mode, study, seed, rng, inputs, {"inputs": ids, "groups": groups, "clips": clips}
    )
