"""R53w. Same M1 event anchors and clips after controlled left cuts."""

import argparse
import random
import secrets
from pathlib import Path

from . import panel as g

l, h, st, p = g.l, g.h, g.st, g.p
CUTS = {"anchor": 0.0, "plus20": 0.020, "plus80": 0.080}


def recordings(batch, row):
    perf, wav, events = h.performance(row)
    fs, x = h.m.fs.read(wav, seconds=9)
    mark, y = batch.performance(*events)
    g.require(mark == row["synth"], "Changed control")
    t = perf.notes[0][0]
    a, b = row["offsets_ms"]
    return {
        label: (l.crop(x, fs, t + 0.001 * a + start), l.crop(y, st.RATE, t + 0.001 * b + start))
        for label, start in CUTS.items()
    }


def prepare(root, out, seed):
    rng = random.Random(seed)
    batch, source = h.provenance(root / "engines", g.SUITE, "control", "NO")
    g.require(source["engine"]["model"]["source"] == g.PARENT, "Source")
    rows = g.selected()
    pairs = {g.key(r): recordings(batch, r) for r in rows}
    parent, _ = l.split(h.panels()["r32"]["rows"])
    checks = {}
    for tag, w in zip(("M_S0_M24", "F_S1_M105"), l.START, strict=True):
        ref = l.pair(root / "control", parent[tag], w)[0]
        checks[tag] = (ref, l.ear.normalized(l.ear.degraded(ref, l.LENGTHS), l.LENGTHS))
    g.require(h.provenance(root / "engines", g.SUITE, "control", "NO")[1] == source, "Audio changed")
    out.mkdir(parents=True)
    mapping = dict(zip(g.WINDOWS, CUTS, strict=True))
    sessions, answers = {}, {}
    for n, group in enumerate(g.layout(rows, rng).values(), 49):
        code = f"j{n}"
        tasks = []

        def add(tag, window, side, pair, kind, queue=tasks):
            r = {"kind": kind, "window": window, "key": side, "id": tag, "mode": "A"}
            queue.append((r, l.QUESTION, "AB", pair if side == "A" else pair[::-1]))

        for tag, w, side in group:
            add(tag, mapping[w], side, pairs[tag][mapping[w]], "primary")
        for tag, side in zip(checks, g.choice.balanced(2, rng), strict=True):
            add(tag, "check", side, checks[tag], "control")
        rng.shuffle(tasks)
        sessions[code], answers[code] = st.pack(out, code, [*st.screens(rng), *tasks])
    p.write_new(out / "qualify.json", answers)
    scripts = (
        __file__,
        g.__file__,
        g.HERE / "trim.md",
        g.HERE / "plan.md",
        l.__file__,
        h.__file__,
        l.ear.__file__,
        st.__file__,
        g.choice.__file__,
        l.booth.__file__,
    )
    p.write_new(
        out / "sealed.json",
        {
            "id": "R53w",
            "time": p.timestamp(),
            "seed": seed,
            "source": source,
            "panel": rows,
            "scripts": {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts},
            "checks": p.digest(out / "qualify.json"),
            "sessions": sessions,
        },
    )
    print(p.digest(out / "sealed.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    a = parser.parse_args()
    prepare(a.root, a.out, a.seed if a.seed is not None else secrets.randbits(128))
