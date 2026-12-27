"""R52c. Interrupted contacts, simultaneous chords and adjacent event order."""

import argparse
import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import sweep as s

p, E, require = s.p, s.Event, s.require
CHORD = (81, 88, 90, 95, 98, 104)
CHOICES = ("control", "catch3", "finish3")


def digest(x):
    return sha256(x.astype("<f4").tobytes()).hexdigest()


def distance(x, y):
    d = x.astype(float) - y
    return s.ref.db(s.ref.rms(d))


def keys(e, fs, gap, reverse=False, after=None):
    tick = fs // 4
    e.reset()
    events = [E.on(round(0.1 * fs), k, 97) for k in CHORD]
    events.extend(E.off(tick - gap, k) for k in CHORD)
    events.extend(E.on(tick, k, 22) for k in (CHORD[::-1] if reverse else CHORD))
    if after:
        events.extend(after(tick))
    y = s.render.schedule(e, tick + round(0.1875 * fs), events, chunk=257)
    require(np.isfinite(y).all() and np.max(abs(y)) < 1, "Chord")
    return y[tick:]


def chords(e, fs, T, W):
    order = {}
    for gap in (T - W, T - W // 2, T - 1, T, T + 1):
        a = keys(e, fs, gap)
        b = keys(e, fs, gap, True)
        y = keys(e, fs, gap + 1, True)
        order[str(gap - T)] = {
            "flip": distance(a, b),
            "next": distance(y, b),
            "normal": digest(a),
            "reverse": digest(b),
        }
    both = {}
    gap = T - W // 2
    for tag, inject in (
        ("ordinary", None),
        ("reset", lambda t: [E.cc(t + 1, 120, 0)]),
        ("up", lambda t: [E.cc(t + 1, 123, 0)]),
        ("release", lambda t: [E.off(t + 1, k) for k in CHORD]),
        ("repeat", lambda t: [E.off(t, k) for k in CHORD] + [E.on(t + 1, k, 46) for k in CHORD]),
        ("noRelease", lambda t: [E.on(t, k, 46) for k in CHORD]),
    ):
        x = keys(e, fs, gap, after=inject)
        if tag == "reset":
            require(not x[1:].any(), "CC120")
        both[tag] = x
    e.reset()
    silence = s.render.schedule(e, 2 * T, [])
    require(not silence.any(), "Reset")
    return order, both


def run_at(root, fs, backend):
    engines = {n: s.native.Engine(s.model.SUITE.inspect(root / "engines", n)[0], fs, backend) for n in CHOICES}
    T, W = round(0.036 * fs), round(0.003 * fs)
    s0 = fs // 4
    order = {}
    cases = []
    extra = {}
    for n, e in engines.items():
        order[n], extra[n] = chords(e, fs, T, W)
    for tag in extra["control"]:
        x, y = extra["control"][tag], extra["finish3"][tag]
        require(np.array_equal(x[: W // 2], y[: W // 2]), "Premature landing")
        require((digest(x) == digest(y)) == (tag == "reset"), f"Unexpected cancellation {tag}")
    gaps = (round(0.025 * fs), T - W - 1, T - W, T - W + 1, T - W // 2, T - 1, T, T + 1)
    for k, cc, (v, w), g in itertools.product(
        (80, 90, 96, 108), (0, 127), ((8, 120), (120, 8), (91, 91)), gaps
    ):
        sig = {}
        for n, e in engines.items():
            x = s.audio(e, fs, g, k, v=v, w=w, cc=cc)
            if n == "finish3":
                z = s.audio(e, fs, g, k, v=v, w=w, cc=cc, chunk=257 if cc else 32)
                require(digest(x) == digest(z), "Partition")
            sig[n] = x
        a = sig["control"]
        cut = s0 + max(0, T - g)
        require(np.array_equal(a[:cut], sig["finish3"][:cut]), "Before contact")
        require(np.array_equal(a[:s0], sig["catch3"][:s0]), "Before note")
        if not T - W < g <= T:
            require(all(digest(x) == digest(a) for x in sig.values()), "Outside loading time")
        cases.append(
            {
                "case": [k, cc, v, w, g],
                "pcm": {n: digest(x) for n, x in sig.items()},
                "change": distance(a[s0:], sig["finish3"][s0:]),
            }
        )
    for e in engines.values():
        e.close()
    return {
        "rate": fs,
        "backend": backend,
        "order": order,
        "coincident": {n: {t: digest(y) for t, y in data.items()} for n, data in extra.items()},
        "rows": cases,
    }


def run(root, path):
    _, builds = s.model.SUITE.instruments(root / "engines")
    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(lambda case: run_at(root, *case), itertools.product(s.RATES, ("sse2", "avx2"))))
    require(builds == s.model.SUITE.instruments(root / "engines")[1], "Build")
    data = {
        "study": "R52c",
        "scripts": {
            Path(f).name: p.digest(f) for f in (__file__, s.__file__, s.native.__file__, s.render.__file__)
        },
        "models": builds,
        "host": p.environment(),
        "measurements": out,
    }
    if not path.exists():
        p.write_new(path, data)
    require(json.loads(path.read_bytes()) == data, "Different run")
    print(p.digest(path))
    for r in out:
        print(
            r["rate"],
            r["backend"],
            sum(x["change"] is not None for x in r["rows"]),
            [[round(r["order"][n]["0"][k], 2) for k in ("flip", "next")] for n in CHOICES],
        )


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("out", type=Path)
    opts = a.parse_args()
    run(opts.root, opts.out)
