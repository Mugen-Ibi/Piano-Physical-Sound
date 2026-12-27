"""R54d. Within-key, same-pedal piano versus forte on the development instrument."""

import argparse
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from . import bands as b

h, l, p, st, g, require = b.h, b.l, b.p, b.st, b.g, b.require
MODES = ("high", "reverse", "middle", "upper")


def select():
    pools = {}
    for row in h.panels()["r32"]["rows"]:
        if row["style"] == "NO" and not row["flags"] and g.key(row)[0] in "PF":
            key = row["keys"][0]
            pools.setdefault(key, {})[g.key(row)[0]] = row
    pairs = {n: d for n, d in sorted(pools.items()) if len(d) == 2 and d["P"]["pedal"] == d["F"]["pedal"]}
    require(len(pairs) == 16 and sum(bool(v["P"]["pedal"]) for v in pairs.values()) == 8, "Pedal balance")
    return pairs


def cut(raw, fs, t):
    high = b.parts(raw, fs, t)["high"]
    mono = h.c.highpass(fs, raw[: 9 * fs]).mean(axis=1)
    d = gcd(fs, st.RATE)
    onset = round(t * fs)

    def split(band):
        full = sosfilt(butter(4, band, fs=fs, btype="bandpass", output="sos"), mono)
        part = full[onset : onset + round(fs * st.SECONDS)]
        x = resample_poly(part, st.RATE // d, fs // d)
        require(len(x) == st.N, "Band length")
        return l.ear.normalized(np.column_stack((x, x)), l.LENGTHS)

    return {"high": high, "reverse": high, "middle": split((1500, 3500)), "upper": split((3500, 8500))}


def probe(rng):
    t = np.arange(st.N) / st.RATE
    for f in rng.sample((2500, 5000, 8000, 12000), 4):
        side = rng.choice("AB")

        def pulses(n, f=f):
            x = np.sin(2 * np.pi * f * t) * np.sin(np.pi * np.minimum(1.0, t * n / st.SECONDS % 1 * 2)) ** 4
            return np.column_stack((x, x))

        pair = [pulses(4), pulses(2)]
        q = "短く鳴る音の回数が多い方を選んでください。A、B、聞き取れないか区別できなければS。"
        yield ({"kind": "carrier", "id": str(f), "key": side}, q, "ABS", pair if side == "A" else pair[::-1])


def prepare(root, out, seed):
    rng = random.Random(seed)
    pairs = select()
    batch, source = h.provenance(root / "engines", g.SUITE, "control", "NO")
    require(source["engine"]["model"]["source"] == g.PARENT, "Parent")
    inputs = [r for pair in pairs.values() for r in pair.values()]
    tracks = {g.key(r): [cut(*args) for args in b.timeline(batch, r)] for r in inputs}
    original, _ = l.split(h.panels()["r32"]["rows"])
    checks = []
    for tag, w in zip(("M_S0_M24", "F_S1_M105"), l.START, strict=True):
        x = l.pair(root / "control", original[tag], w)[0]
        checks.append((tag, [x, l.ear.normalized(l.ear.degraded(x, l.LENGTHS), l.LENGTHS)]))
    require(h.provenance(root / "engines", g.SUITE, "control", "NO")[1] == source, "Changed source")
    out.mkdir(parents=True)
    sessions, answers = {}, {}
    mapping = {}
    for pedal in (False, True):
        keys = [k for k, z in pairs.items() if bool(z["P"]["pedal"]) == pedal]
        for k, side in zip(keys, g.choice.balanced(8, rng), strict=True):
            mapping[k] = side
    for i, mode in enumerate(MODES):
        queues = [[], []]
        for ped in (False, True):
            for pos in "AB":
                keys = [k for k, z in pairs.items() if bool(z["P"]["pedal"]) == ped and mapping[k] == pos]
                require(len(keys) == 4, "Strata")
                for k, start in zip(keys, g.choice.balanced(4, rng), strict=True):
                    for q, d in zip(queues, "PF" if start == "A" else "FP", strict=True):
                        r = pairs[k][d]
                        name = g.key(r)
                        side = pos if i % 2 == 0 else g.choice.reverse(pos)
                        data = {
                            "kind": "primary",
                            "id": name,
                            "mode": "A",
                            "midi": k,
                            "window": mode,
                            "key": side,
                        }
                        pair = [a[mode] for a in tracks[name]]
                        q.append((data, l.QUESTION, "AB", pair if side == "A" else pair[::-1]))
        for j, items in enumerate(queues):
            code = f"j{67 + i * 2 + j}"
            for (name, a), pos in zip(checks, g.choice.balanced(2, rng), strict=True):
                items.append(
                    (
                        {"kind": "control", "id": name, "key": pos},
                        l.QUESTION,
                        "AB",
                        a if pos == "A" else a[::-1],
                    )
                )
            rng.shuffle(items)
            sessions[code], answers[code] = st.pack(out, code, [*st.screens(rng), *items, *probe(rng)])
    p.write_new(out / "qualify.json", answers)
    scripts = (
        __file__,
        b.__file__,
        b.HERE / "matched.md",
        h.__file__,
        g.__file__,
        st.__file__,
        l.__file__,
        l.ear.__file__,
        l.booth.__file__,
        g.choice.__file__,
        Path(st.__file__).with_name("LONG.md"),
    )
    p.write_new(
        out / "sealed.json",
        {
            "id": "R54d",
            "seed": seed,
            "time": p.timestamp(),
            "source": source,
            "panel": inputs,
            "checks": p.digest(out / "qualify.json"),
            "sessions": sessions,
            "scripts": {Path(x).resolve().relative_to(p.ROOT).as_posix(): p.digest(x) for x in scripts},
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
