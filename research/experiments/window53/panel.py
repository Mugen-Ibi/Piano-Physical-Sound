"""R53a. Single notes, matched in pitch and performance across three different windows."""

import argparse
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from research.experiments.catch52.model import SUITE
from research.experiments.listening import choice
from research.experiments.strike48 import listen as l

h, p, st, require = l.h, l.p, l.st, l.require
HERE = Path(__file__).resolve().parent
PANEL = [
    "M0",
    "F0",
    "P1",
    "P1",
    "M0",
    "F1",
    "M1",
    "P0",
    "F1",
    "M0",
    "P0",
    "P1",
    "F0",
    "M0",
    "F1",
    "M1",
    "P1",
    "P0",
    "F1",
    "F0",
    "P0",
    "M1",
    "M1",
    "F0",
]
WINDOWS = ("first", "held", "center")
PARENT = "343395634626770e59993156249754617a36f763"


def selected():
    ids = [
        f"MAPS_ISOL_NO_{name[0]}_S{name[1]}_M{k}_ENSTDkCl"
        for k, name in zip(range(21, 91, 3), PANEL, strict=True)
    ]
    rows = {x["id"]: x for x in h.panels()["r32"]["rows"] if x["style"] == "NO" and not x["flags"]}
    require(len(set(ids)) == 24 and set(ids) <= rows.keys(), "Wrong selection")
    return [rows[k] for k in ids]


def key(row):
    return row["id"].removeprefix("MAPS_ISOL_NO_").removesuffix("_ENSTDkCl")


def crops(y, fs, t):
    raw = h.c.highpass(fs, y[: 9 * fs])
    d = gcd(st.RATE, fs)

    def crop(offset):
        start = round(fs * (t + offset))
        end = start + round(st.SECONDS * fs)
        require(0 <= start < end <= len(raw), "Short track")
        return resample_poly(raw[start:end], st.RATE // d, fs // d, axis=0)

    a, b = crop(-0.04), crop(0.25)
    c = np.repeat(b.mean(axis=1, keepdims=True), 2, axis=1)
    return {n: l.ear.normalized(x, l.LENGTHS) for n, x in zip(WINDOWS, (a, b, c), strict=True)}


def render_pair(batch, row):
    perf, wav, events = h.performance(row)
    t, end, _, _ = perf.notes[0]
    a, b = row["offsets_ms"]
    require(len(perf.notes) == 1 and t + 1.85 + max(a, b) * 0.001 < end, "Contains release")
    fs, x = h.m.fs.read(wav, seconds=9)
    mark, y = batch.performance(*events)
    require(mark == row["synth"], "Unexpected control")
    return crops(x, fs, t + 0.001 * a), crops(y, st.RATE, t + 0.001 * b)


def layout(rows, rng):
    sessions = {f"j{i}": [] for i in range(43, 49)}
    for category in sorted(set(PANEL)):
        base = [key(r) for r, label in zip(rows, PANEL, strict=True) if label == category]
        require(len(base) == 4, "Unbalanced")
        for i, window in enumerate(WINDOWS):
            sample = rng.sample(base, len(base))
            for r in range(2):
                group = sessions[f"j{43 + 2 * i + r}"]
                for j, code in enumerate("AB"):
                    group.append((sample[2 * r + j], window, code))
    return sessions


def prepare(root, out, seed):
    rng = random.Random(seed)
    batch, source = h.provenance(root / "engines", SUITE, "control", "NO")
    require(source["engine"]["model"]["source"] == PARENT, "Different engine")
    rows = selected()
    pairs = {key(r): render_pair(batch, r) for r in rows}
    require(h.provenance(root / "engines", SUITE, "control", "NO")[1] == source, "Changed audio")
    original, _ = l.split(h.panels()["r32"]["rows"])
    controls = {
        tag: l.pair(root / "control", original[tag], window)[0]
        for tag, window in zip(("M_S0_M24", "F_S1_M105"), l.START, strict=True)
    }
    out.mkdir(parents=True)
    manifest, checks = {}, {}
    for code, group in layout(rows, rng).items():
        tasks = []
        for name, window, side in group:
            a, b = (part[window] for part in pairs[name])
            record = {"kind": "primary", "id": name, "key": side, "window": window, "mode": "A"}
            tasks.append((record, l.QUESTION, "AB", [a, b] if side == "A" else [b, a]))
        for (tag, x), side in zip(controls.items(), choice.balanced(2, rng), strict=True):
            y = l.ear.normalized(l.ear.degraded(x, l.LENGTHS), l.LENGTHS)
            record = {"kind": "control", "id": tag, "key": side}
            tasks.append((record, l.QUESTION, "AB", [x, y] if side == "A" else [y, x]))
        rng.shuffle(tasks)
        manifest[code], checks[code] = st.pack(out, code, [*st.screens(rng), *tasks])
    p.write_new(out / "qualify.json", checks)
    scripts = (
        __file__,
        HERE / "plan.md",
        l.__file__,
        l.ear.__file__,
        h.__file__,
        st.__file__,
        l.booth.__file__,
        choice.__file__,
    )
    p.write_new(
        out / "sealed.json",
        {
            "id": "R53a",
            "seed": seed,
            "time": p.timestamp(),
            "source": source,
            "panel": rows,
            "scripts": {Path(s).resolve().relative_to(p.ROOT).as_posix(): p.digest(s) for s in scripts},
            "checks": p.digest(out / "qualify.json"),
            "sessions": manifest,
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
