"""R48b. Fixed M1 alignment, independent listening order and direct controls."""

import argparse
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from research.experiments.listen_pairs import ear
from research.experiments.listening import booth
from research.experiments.listening import stimuli as st

from . import cohort as h

p, require = h.p, h.require
OLD = {"M_S0_M24", "P_S1_M57", "F_S1_M105"}
FLAG = "P_S1_M108"
QUESTION = "前半Aと後半Bのうち、実際のアコースティックピアノを録音した音はどちらですか。AかBを選んでください。"
LENGTHS = dict(ear.FORMAT, seconds=st.SECONDS, rate=st.RATE, mono=False)
START = {"first": -0.04, "last": -1.05}


def name(row):
    return row["id"].removeprefix("MAPS_ISOL_RE_").removesuffix("_ENSTDkCl")


def split(rows):
    index = {name(r): r for r in rows if r["style"] == "RE"}
    require(len(index) == 28 and {k for k, v in index.items() if v["flags"]} == {FLAG}, "Different M1 cohort")
    return index, sorted(set(index) - OLD - {FLAG})


def order(names, rng):
    require(len(names) == len(set(names)) == 24, "Need 24 different recordings")
    slots = {f"j{i}": [] for i in range(15, 19)}
    rng.shuffle(names)
    for i in range(4):
        answers = list("AAABBB")
        rng.shuffle(answers)
        for key, k in zip(names[i * 6 : i * 6 + 6], answers, strict=True):
            slots[f"j{i + 15}"].append((key, "first", k))
            slots[f"j{(i + 1) % 4 + 15}"].append((key, "last", "A" if k == "B" else "B"))
    for group in slots.values():
        require(len({v[0] for v in group}) == len(group) == 12, "Repeated task")
        rng.shuffle(group)
    return slots


def crop(signal, rate, origin):
    y = h.c.highpass(rate, signal[: 9 * rate])
    left = round(rate * origin)
    right = left + round(st.SECONDS * rate)
    require(0 <= left < right <= len(y), "Not enough audio")
    g = gcd(st.RATE, rate)
    return ear.normalized(resample_poly(y[left:right], st.RATE // g, rate // g, axis=0), LENGTHS)


def sources(root):
    result = h.read(root / "done.json")["result"]
    require(
        result["start"] == p.digest(root / "start.json") and result["rows"] == p.digest(root / "rows.json"),
        "Modified sources",
    )
    data = h.read(root / "rows.json")
    require(result["count"] == len(data) and len(result["tracks"]) == 28, "Missing performances")
    for k, v in result["tracks"].items():
        require(p.digest(root / (k + ".npy")) == v, "Different samples")
    return data


def pair(root, row, which):
    perf, wav, _ = h.performance(row)
    t = perf.notes[0 if which == "first" else -1][0] + START[which]
    a, b = row["offsets_ms"]
    xrate, x = h.m.fs.read(wav, seconds=9)
    y = np.load(root / (row["id"] + ".npy"), allow_pickle=False).astype(float)
    return crop(x, xrate, t + a / 1000), crop(y, st.RATE, t + b / 1000)


def study(root, out, seed):
    rng = random.Random(seed)
    rows = sources(root)
    require(rows == h.panels()["r32"]["rows"], "Expected R48a")
    index, names = split(rows)
    sessions = order(names, rng)
    manifest = {}
    checks = {}
    out.mkdir(parents=True)
    for code, group in sessions.items():
        task = []
        controls = [
            (k, w, k0) for k, w, k0 in zip(["M_S0_M24", "F_S1_M105"], START, rng.sample("AB", 2), strict=True)
        ]
        for key, w, correct in group + controls:
            a, b = pair(root, index[key], w)
            sentinel = key in OLD
            if sentinel:
                b = ear.normalized(ear.degraded(a, LENGTHS), LENGTHS)
            require(not np.array_equal(a, b), "Identical choices")
            record = {"id": key, "window": w, "kind": "control" if sentinel else "primary", "key": correct}
            task.append((record, QUESTION, "AB", [a, b] if correct == "A" else [b, a]))
        rng.shuffle(task)
        manifest[code], checks[code] = st.pack(out, code, [*st.screens(rng), *task])
    p.write_new(out / "qualify.json", checks)
    scripts = (
        *[Path(f) for f in (__file__, st.__file__, booth.__file__, h.__file__, ear.__file__)],
        h.HERE / "listen.md",
    )
    origin = {
        "id": "R48b",
        "time": p.timestamp(),
        "seed": seed,
        "sessions": manifest,
        "source": p.digest(root / "done.json"),
        "scripts": {s.relative_to(p.ROOT).as_posix(): p.digest(s) for s in scripts},
        "checks": p.digest(out / "qualify.json"),
    }
    p.write_new(out / "sealed.json", origin)
    print("R48b", p.digest(out / "sealed.json"), len(manifest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    study(args.root, args.out, secrets.randbits(128) if args.seed is None else args.seed)
