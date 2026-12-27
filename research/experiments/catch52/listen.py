"""R52d/e. Actual repeat timings and an enriched set of one-sample interruptions."""

import argparse
import random
import secrets
from pathlib import Path

import numpy as np

from research.experiments.unison49 import listen as u

from . import sweep as s

l, choice = u.l, u.choice
HERE = Path(__file__).resolve().parent
MODES = {"B": ("R52d", 39), "D": ("R52e", 41)}
ENGINES = ("control", "finish3")
LAST = ("F_S0_M84", "M_S1_M81", "M_S1_M93", "M_S1_M96", "P_S0_M84", "P_S0_M93")
PROBES = (
    (80, 86, 36, 147, 0),
    (87, 34, 94, 104, 127),
    (90, 80, 80, 140, 0),
    (94, 17, 29, 114, 127),
    (98, 95, 44, 155, 0),
    (105, 25, 25, 126, 127),
)


def probe(e, key, v, w, step, cc):
    e.reset()
    events = [s.Event.cc(0, 64, cc)]
    for i in range(9):
        t = 48 * (60 + step * i)
        gap = (1727, 1729, 1728, 1656)[i % 4]
        events.extend([s.Event.on(t, key, w if i % 2 else v), s.Event.off(t + step * 48 - gap, key)])
    x = s.render.schedule(e, l.st.N, events, chunk=257)
    l.require(np.isfinite(x).all() and np.max(abs(x)) < 1, "Invalid stream")
    return l.crop(x.astype(float), 48000, 0.0)


def prepare(root, out, mode, seed):
    study, index = MODES[mode]
    rng = random.Random(seed)
    rows = u.recordings(root, ENGINES)
    parent, eligible = l.split(l.h.panels()["r32"]["rows"])
    l.require(rows["control"] == parent and set(LAST) <= set(eligible), "Panel")
    pairs = []
    for key in LAST:
        a, b = (rows[n][key] for n in ENGINES)
        l.require(
            not b["flags"]
            and all(a[k] == b[k] for k in ("real", "midi", "keys", "velocities", "pedal", "offsets_ms")),
            "Alignment",
        )
        (ref, x), (check, y) = (l.pair(root / n, rows[n][key], "last") for n in ENGINES)
        l.require(np.array_equal(ref, check), "Changed reference")
        pairs.append((key, "last", x, y))
    functions = []
    hashes = {n: s.p.digest(root / n / "done.json") for n in ENGINES}
    for n in ENGINES:
        library, _ = s.model.SUITE.inspect(root / "engines", n)
        hashes[n + "-library"] = s.p.digest(library)
        with s.native.Engine(library, 48000, "avx2") as e:
            functions.append([probe(e, *case) for case in PROBES])
    for entry, x, y in zip(PROBES, *functions, strict=True):
        pairs.append(("edge_M" + str(entry[0]), "edge", x, y))
    order = choice.balanced(6, rng) + choice.balanced(6, rng)
    matches = choice.balanced(6, rng) + choice.balanced(6, rng)
    sessions = {f"j{index}": [], f"j{index + 1}": []}
    for (key, window, x, y), post, match in zip(pairs, order, matches, strict=True):
        l.require(not np.array_equal(x, y), "No change")
        item = {"kind": "primary", "id": key, "window": window}
        for i, group in enumerate(sessions.values()):
            group.append(choice.task(mode, item, choice.reverse(post) if i else post, x, y, match=match))
    ref, x = l.pair(root / "control", parent["P_S1_M57"], "first")
    _, y = l.pair(root / "control", parent["F_S1_M105"], "first")
    for group, key in zip(sessions.values(), choice.balanced(2, rng), strict=True):
        group.extend(choice.controls(mode, key, x, y, ref))
    choice.prepare(
        out,
        sessions,
        mode,
        study,
        seed,
        rng,
        [
            __file__,
            u.__file__,
            l.__file__,
            l.h.__file__,
            l.ear.__file__,
            s.model.__file__,
            s.render.__file__,
            s.native.__file__,
            HERE / "listen.md",
        ],
        hashes,
    )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("mode", choices=MODES)
    a.add_argument("root", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--seed", type=int)
    z = a.parse_args()
    prepare(z.root, z.out, z.mode, z.seed if z.seed is not None else secrets.randbits(128))
