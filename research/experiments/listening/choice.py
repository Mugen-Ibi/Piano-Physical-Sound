"""Blinded, level-matched two-way choices and exact-copy ABX using the original booth."""

from pathlib import Path

import numpy as np

from research.experiments.listening import booth
from research.experiments.listening import stimuli as st
from research.framework import provenance as p

PROMPTS = {
    "B": "AとBではどちらが自然なピアノの響きに聴こえますか。A、B、判断できる差がなければS。",
    "C": "順に基準音、A、Bです。基準音の響きに近いのはどちらですか。A、B、判断できる差がなければS。",
    "D": "順にA、B、Xです。Xと全く同じ音はどちらですか。AかBを選んでください。",
    "F": "AとBのピアノの響きは聴いて違いますか。違えばD、聴き分けられなければS。気づいた特徴を述べてください。",
}
CHOICES = {"B": "ABS", "C": "ABS", "D": "AB", "F": "DS"}


def task(mode, record, second, a, b, ref=None, match=None):
    if second not in ("A", "B"):
        raise ValueError("Masked position")
    series = [b, a] if second == "A" else [a, b]
    if mode == "C":
        if ref is None:
            raise ValueError("No reference")
        series.insert(0, ref)
    if mode == "D":
        if match not in ("A", "B") or np.array_equal(a, b):
            raise ValueError("Invalid ABX")
        record = record | {"key": match}
        series.append(series[0 if match == "A" else 1])
    return (record | {"mode": mode, "second": second}, PROMPTS[mode], CHOICES[mode], series)


def late(mode, key):
    t = np.arange(st.N) / st.RATE

    def envelope(on, end):
        return np.sin(np.pi * np.clip((t - on) / (end - on), 0, 1)) ** 2

    tone = np.sin(2 * np.pi * 284 * t) * (envelope(0.03, 0.45) + envelope(0.5, 0.95))
    beep = np.sin(2 * np.pi * 1370 * t) * envelope(1.28, 1.57)
    z, y = (np.column_stack((v, v)) for v in (tone, tone + beep))
    pair = [y, z] if key == "A" else [z, y]
    question = "最後の方で高いピッという音が加わるのはAとBのどちらですか。AかB。"
    if mode == "C":
        pair.insert(0, z)
        question = "順に基準音、A、Bです。" + question
    if mode == "D":
        pair.append(z)
        question = "順にA、B、Xです。" + question
    return ({"id": "tail", "kind": "control", "key": key}, question, "AB", pair)


def controls(mode, key, x, y, ref):
    if mode == "D":
        comparison = task(mode, {"id": "reference", "kind": "control"}, "B", x, y, match=key)
    else:
        comparison = task(mode, {"id": "copy", "kind": "control", "key": "S"}, key, x, x, ref=ref)
    return [late(mode, "B" if key == "A" else "A"), comparison]


def balanced(n, rng):
    if n % 2:
        raise ValueError("Even count required")
    order = list("AB" * (n // 2))
    rng.shuffle(order)
    return order


def reverse(c):
    return {"A": "B", "B": "A"}[c]


def prepare(out, pairs, mode, study, seed, rng, dependencies, extra):
    if mode not in PROMPTS or not pairs:
        raise ValueError("Unknown design")
    out.mkdir(parents=True)
    sessions, checks = {}, {}
    for code, task_list in pairs.items():
        rng.shuffle(task_list)
        sessions[code], checks[code] = st.pack(out, code, [*st.screens(rng), *task_list])
    p.write_new(out / "qualify.json", checks)
    scripts = [__file__, st.__file__, booth.__file__, *dependencies]
    marks = {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts}
    p.write_new(
        out / "sealed.json",
        {
            "id": study,
            "time": p.timestamp(),
            "mode": mode,
            "seed": seed,
            "sessions": sessions,
            "checks": p.digest(out / "qualify.json"),
            "scripts": marks,
            "inputs": extra,
        },
    )
    print(p.digest(out / "sealed.json"))
