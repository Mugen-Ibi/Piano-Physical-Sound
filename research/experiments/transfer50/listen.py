"""R50c/d. Keep the two questions separate with first and last repeated strikes."""

import argparse
import random
import secrets
from pathlib import Path

import numpy as np

from research.experiments.listening import choice
from research.experiments.strike48 import listen as l
from research.experiments.unison49 import listen as u

HERE = Path(__file__).resolve().parent
FIRST = ("P_S0_M54", "P_S0_M69", "M_S0_M63", "P_S1_M63", "P_S1_M72", "F_S1_M75")
LAST = ("F_S0_M45", "M_S0_M66", "P_S0_M93", "M_S1_M36", "F_S1_M66", "M_S1_M81")
IDS = {"B": ("R50c", 29), "C": ("R50d", 31)}


def setup(root, out, mode, seed, *, candidate, study, index, first, last, dependencies):
    folders = ("control", candidate)
    rows = u.recordings(root, folders)
    original, eligible = l.split(l.h.panels()["r32"]["rows"])
    l.require(
        rows["control"] == original and len(set(first + last)) == 12 and set(first + last) <= set(eligible),
        "Controls",
    )
    rng = random.Random(seed)
    sessions = {f"j{index}": [], f"j{index + 1}": []}
    for window, names in (("first", first), ("last", last)):
        order = choice.balanced(len(names), rng)
        for name, post in zip(names, order, strict=True):
            a, b = (rows[f][name] for f in folders)
            l.require(
                not b["flags"]
                and all(a[k] == b[k] for k in ("real", "midi", "keys", "velocities", "pedal", "offsets_ms")),
                "Unmatched condition",
            )
            ref, x = l.pair(root / folders[0], a, window)
            same, y = l.pair(root / folders[1], b, window)
            l.require(np.array_equal(ref, same) and not np.array_equal(x, y), "Audio mismatch")
            item = {"id": name, "kind": "primary", "window": window}
            for i, group in enumerate(sessions.values()):
                group.append(choice.task(mode, item, choice.reverse(post) if i else post, x, y, ref=ref))
    ref, x = l.pair(root / "control", original["P_S1_M57"], "first")
    _, y = l.pair(root / "control", original["F_S1_M105"], "first")
    for group, key in zip(sessions.values(), choice.balanced(2, rng), strict=True):
        group.extend(choice.controls(mode, key, x, y, ref))
    inputs = {f: l.p.digest(root / f / "done.json") for f in folders}
    choice.prepare(
        out,
        sessions,
        mode,
        study,
        seed,
        rng,
        [__file__, u.__file__, l.__file__, l.h.__file__, l.ear.__file__, *dependencies],
        inputs,
    )


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("mode", choices=IDS)
    arg.add_argument("root", type=Path)
    arg.add_argument("out", type=Path)
    arg.add_argument("--seed", type=int)
    a = arg.parse_args()
    study, index = IDS[a.mode]
    setup(
        a.root,
        a.out,
        a.mode,
        a.seed if a.seed is not None else secrets.randbits(128),
        candidate="map3Half",
        study=study,
        index=index,
        first=FIRST,
        last=LAST,
        dependencies=(HERE / "listen.md", HERE / "model.py"),
    )
