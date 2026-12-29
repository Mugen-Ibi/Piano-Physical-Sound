"""R54a. Counterbalanced onset, its mid signal, and complementary mid bands."""

import argparse
import json
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfiltfilt

from research.experiments.window53 import panel as g
from research.experiments.window53 import trim

h, l, st, p, require = g.h, g.l, g.st, g.p, g.require
HERE = Path(__file__).resolve().parent
PREVIOUS = p.ROOT / "research/measurements/rd07/window53-w.jsonl"
PIN = "0c05b89681a77ab36294901c302b11f0679bfe3658b00327729702a5a3415df0"
MODES = ("reverse", "mono", "low", "high")


def timeline(batch, row):
    perf, wav, events = h.performance(row)
    fs, x = h.m.fs.read(wav, seconds=9)
    mark, y = batch.performance(*events)
    require(mark == row["synth"], "Changed rendering")
    t = perf.notes[0][0]
    a, b = row["offsets_ms"]
    return (x, fs, t + 0.001 * a), (y, st.RATE, t + 0.001 * b)


def parts(data, rate, t):
    raw = h.c.highpass(rate, data[: 9 * rate])
    start = round(t * rate)
    end = start + round(st.SECONDS * rate)
    require(0 < start < end < len(raw), "Clip")
    mono = raw.mean(axis=1, keepdims=True)
    low = sosfiltfilt(butter(2, 1500.0, fs=rate, output="sos"), mono, axis=0)
    d = gcd(st.RATE, rate)

    def make(v):
        s = resample_poly(v[start:end], st.RATE // d, rate // d, axis=0)
        return l.ear.normalized(np.broadcast_to(s, (st.N, 2)), l.LENGTHS)

    return {n: make(v) for n, v in zip(MODES, (raw, mono, low, mono - low), strict=True)}


def diagnostics(rng):
    t = np.arange(st.N) / st.RATE
    for j, side in enumerate(g.choice.balanced(4, rng)):
        label = "左" if j % 2 else "右"
        freq = rng.uniform(370, 1250)
        s = np.sin(2 * np.pi * freq * t) * np.sin(np.pi * t / st.SECONDS) ** 2
        x = np.column_stack((s, np.zeros_like(s)))
        if label == "右":
            x = x[:, ::-1]
        a, b = x, x[:, ::-1]
        require(np.array_equal(a.sum(1), b.sum(1)), "Mono cue")
        q = f"{label}側だけから聞こえる音はAとBのどちらですか。左右を区別できなければS。"
        yield ({"kind": "channel", "key": side, "id": f"pan{j}"}, q, "ABS", [a, b] if side == "A" else [b, a])


def prepare(root, out, seed):
    rng = random.Random(seed)
    require(p.digest(PREVIOUS) == PIN, "Original answers")
    previous = [json.loads(q) for q in PREVIOUS.read_bytes().splitlines()]
    keys = {
        r["id"]: g.choice.reverse(r["key"])
        for r in previous
        if r["kind"] == "primary" and r["window"] == "anchor" and r["valid"]
    }
    batch, source = h.provenance(root / "engines", g.SUITE, "control", "NO")
    require(source["engine"]["model"]["source"] == g.PARENT, "Source")
    rows = g.selected()
    pairs = {g.key(r): [parts(*args) for args in timeline(batch, r)] for r in rows}
    for row in rows:
        x, y = trim.recordings(batch, row)["anchor"]
        require(
            all(np.array_equal(item["reverse"], z) for item, z in zip(pairs[g.key(row)], (x, y), strict=True)),
            "Different original",
        )
    checks = {}
    original, _ = l.split(h.panels()["r32"]["rows"])
    for tag, w in zip(("M_S0_M24", "F_S1_M105"), l.START, strict=True):
        ref = l.pair(root / "control", original[tag], w)[0]
        checks[tag] = (ref, l.ear.normalized(l.ear.degraded(ref, l.LENGTHS), l.LENGTHS))
    require(h.provenance(root / "engines", g.SUITE, "control", "NO")[1] == source, "Different engine")
    out.mkdir(parents=True)
    sessions, answers = {}, {}
    for i, mode in enumerate(MODES):
        groups = [[], []]
        for label in sorted(set(g.PANEL)):
            for side in "AB":
                pool = [
                    g.key(r)
                    for r, c in zip(rows, g.PANEL, strict=True)
                    if c == label and keys[g.key(r)] == side
                ]
                for queue, name in zip(groups, rng.sample(pool, len(pool)), strict=True):
                    order = [v[mode] for v in pairs[name]]
                    record = {"kind": "primary", "mode": "A", "window": mode, "id": name, "key": side}
                    queue.append((record, l.QUESTION, "AB", order if side == "A" else order[::-1]))
        for j, queue in enumerate(groups):
            code = f"j{55 + 2 * i + j}"
            for (tag, pair), side in zip(checks.items(), g.choice.balanced(2, rng), strict=True):
                rec = {"kind": "control", "key": side, "id": tag}
                queue.append((rec, l.QUESTION, "AB", pair if side == "A" else pair[::-1]))
            rng.shuffle(queue)
            sessions[code], answers[code] = st.pack(out, code, [*st.screens(rng), *queue, *diagnostics(rng)])
    p.write_new(out / "qualify.json", answers)
    scripts = (
        __file__,
        HERE / "plan.md",
        g.__file__,
        trim.__file__,
        l.__file__,
        l.ear.__file__,
        h.__file__,
        st.__file__,
        l.booth.__file__,
        g.choice.__file__,
    )
    p.write_new(
        out / "sealed.json",
        {
            "id": "R54a",
            "time": p.timestamp(),
            "seed": seed,
            "source": source,
            "panel": rows,
            "orderFrom": PIN,
            "scripts": {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts},
            "checks": p.digest(out / "qualify.json"),
            "sessions": sessions,
        },
    )
    print(p.digest(out / "sealed.json"))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--seed", type=int)
    z = a.parse_args()
    prepare(z.root, z.out, z.seed if z.seed is not None else secrets.randbits(128))
