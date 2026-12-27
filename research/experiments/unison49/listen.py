"""R49c-e. Never mix naturalness, reference match and ABX within a session."""

import argparse
import random
import secrets
from pathlib import Path

import numpy as np

from research.experiments.listening import choice
from research.experiments.strike48 import listen as l

HERE = Path(__file__).resolve().parent
PAIRS = (
    "F_S1_M66",
    "F_S1_M72",
    "F_S1_M75",
    "M_S1_M81",
    "M_S1_M93",
    "P_S1_M63",
    "F_S0_M45",
    "M_S0_M63",
    "M_S0_M66",
    "P_S0_M69",
    "F_S0_M84",
    "P_S0_M93",
)
IDS = {"B": ("R49c", 21), "C": ("R49d", 23), "D": ("R49e", 25)}


def recordings(root, names):
    out = {}
    for folder in names:
        rows = l.sources(root / folder)
        out[folder] = {l.name(r): r for r in rows if r["style"] == "RE"}
        l.require(len(out[folder]) == 28, "Missing tracks")
    return out


def setup(root, out, mode, seed):
    folders = ("control", "both")
    rows = recordings(root, folders)
    l.require(rows["control"] == l.split(l.h.panels()["r32"]["rows"])[0], "Not the fixed control")
    study, index = IDS[mode]
    rng = random.Random(seed)
    order = choice.balanced(6, rng) + choice.balanced(6, rng)
    key = choice.balanced(12, rng)
    clear = choice.balanced(2, rng)
    sessions = {f"j{index}": [], f"j{index + 1}": []}
    for name, post, x in zip(PAIRS, order, key, strict=True):
        signals = [l.pair(root / f, rows[f][name], "first") for f in folders]
        (ref, a), (same, b) = signals
        l.require(np.array_equal(ref, same) and not np.array_equal(a, b), "Incorrect pairing")
        record = {"id": name, "kind": "primary", "window": "first"}
        for i, group in enumerate(sessions.values()):
            # The second layout reverses A/B. Reuse the X position so its identity changes.
            group.append(choice.task(mode, record, choice.reverse(post) if i else post, a, b, ref=ref, match=x))
    ref, a = l.pair(root / "control", rows["control"]["P_S1_M57"], "first")
    _, z = l.pair(root / "control", rows["control"]["F_S1_M105"], "first")
    for group, c in zip(sessions.values(), clear, strict=True):
        group.extend(choice.controls(mode, c, a, z, ref))
    inputs = {f: l.p.digest(root / f / "done.json") for f in folders}
    choice.prepare(
        out,
        sessions,
        mode,
        study,
        seed,
        rng,
        [__file__, l.__file__, l.h.__file__, l.ear.__file__, HERE / "listen.md"],
        inputs,
    )


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("mode", choices=IDS)
    arg.add_argument("root", type=Path)
    arg.add_argument("out", type=Path)
    arg.add_argument("--seed", type=int)
    args = arg.parse_args()
    setup(args.root, args.out, args.mode, args.seed if args.seed is not None else secrets.randbits(128))
