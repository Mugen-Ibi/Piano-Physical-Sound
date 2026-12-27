"""Matched controls and interventions on the existing M1 development split."""

import random
from pathlib import Path

import numpy as np

from research.experiments.strike48 import listen as l

from . import choice

h, p, require = l.h, l.p, l.require


def selected(root, suite, variant):
    saved = root / "dev" / variant
    rows = l.sources(saved)
    batch, identity = h.provenance(root / "engines", suite, variant, "dev")
    require(identity == h.read(saved / "start.json")["identity"], "Model or render changed")
    return {r["id"]: r for r in rows}, batch, p.digest(saved / "done.json")


def matched(row, parent, window, start, streams):
    require(not row["flags"] and not parent["flags"], "Flagged material")
    require(
        all(row[k] == parent[k] for k in ("id", "real", "midi", "keys", "velocities", "pedal", "offsets_ms")),
        "Different condition",
    )
    perf, wav, gesture = h.performance(row)
    t = perf.notes[-1 if window == "last" else 0][0] + start
    a, b = row["offsets_ms"]
    fs, x = h.m.fs.read(wav, seconds=9)
    ref = l.crop(x, fs, t + 0.001 * a)
    clips = []
    for stream, track in zip(streams, (parent, row), strict=True):
        digest, signal = stream.performance(*gesture)
        require(digest == track["synth"], "Changed wave")
        clips.append(l.crop(signal, h.pcm.RATE, t + 0.001 * b))
    require(not np.array_equal(*clips), "Identical")
    return ref, *clips


def prepare(root, out, seed, suite, candidate, mode, study, first, groups, scripts):
    rng = random.Random(seed)
    choices = ("control", candidate)
    trials = [selected(root, suite, n) for n in choices]
    inputs = dict(zip(choices, [z[2] for z in trials], strict=True))
    base, change = (z[0] for z in trials)
    require(list(base.values()) == h.panels()["r32"]["rows"], "Unexpected baseline")
    order = {f"j{first}": [], f"j{first + 1}": []}
    clips = []
    used = set()
    for window, start, ids in groups:
        positions = choice.balanced(len(ids), rng)
        correct = choice.balanced(len(ids), rng)
        for name, side, letter in zip(ids, positions, correct, strict=True):
            require(name not in used, "Duplicate performance")
            used.add(name)
            row = change[name]
            ref, x, y = matched(row, base[name], window, start, [z[1] for z in trials])
            item = {
                "id": name,
                "kind": "primary",
                "keys": row["keys"],
                "midi": min(row["keys"]),
                "window": window,
            }
            for i, queue in enumerate(order.values()):
                queue.append(
                    choice.task(mode, item, choice.reverse(side) if i else side, x, y, ref=ref, match=letter)
                )
            clips.append((name, float(10 * np.log10(np.mean((x - y) ** 2)))))
    original, _ = l.split(list(base.values()))
    ref, x = l.pair(root / "dev" / "control", original["P_S1_M57"], "first")
    _, y = l.pair(root / "dev" / "control", original["F_S1_M105"], "first")
    for queue, side in zip(order.values(), choice.balanced(2, rng), strict=True):
        queue.extend(choice.controls(mode, side, x, y, ref))
    require(inputs == {n: selected(root, suite, n)[2] for n in choices}, "Changed inputs")
    choice.prepare(
        out,
        order,
        mode,
        study,
        seed,
        rng,
        [Path(__file__), l.__file__, l.h.__file__, l.ear.__file__, *scripts],
        {"inputs": inputs, "groups": groups, "relativeRmsDb": clips},
    )
