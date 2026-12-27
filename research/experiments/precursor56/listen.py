"""R56a. Cues before the detector threshold, with a shared in-band timing marker."""

import argparse
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from research.experiments.onset54 import matched as m

g, h, p, st, l, b, require = m.g, m.h, m.p, m.st, m.l, m.b, m.require
HERE = Path(__file__).resolve().parent
WINDOWS = {"bed": (-240, -205), "before": (-40, -5), "both": (-40, 120), "after": (0, 120)}
Q = "AとBの同じ短い合図音の後、それぞれの抜粋のうち本物のピアノ録音から切り出したのはどちらですか。迷ってもAかB。"
TICK = st.RATE // 1000
ANCHOR = 520 * TICK


def signal():
    s = np.zeros((st.N, 2))
    t = np.arange(65 * TICK) / st.RATE
    a = np.sin(2 * np.pi * 620 * t) * np.sin(np.pi * t / 0.065) ** 2
    s[50 * TICK : 115 * TICK] = a[:, None]
    return s


def parts(y, fs, start):
    # Causal conditioning. Zero-extend each cut for resampling.
    x = sosfilt(butter(3, 20, fs=fs, btype="high", output="sos"), y[: fs * 9], axis=0)

    def frame(ms):
        return round((start + ms / 1000) * fs)

    require(frame(-240) > 0 and frame(330) <= len(x), "Onset")
    scale = np.sqrt(np.mean(x[frame(30) : frame(330)] ** 2))
    require(np.isfinite(scale) and scale > 1e-7, "Anchor")
    d = gcd(st.RATE, fs)
    result = {}
    for name, (left, right) in WINDOWS.items():
        crop = resample_poly(x[frame(left) : frame(right)], st.RATE // d, fs // d, axis=0) / scale
        n = (right - left) * TICK
        require(abs(len(crop) - n) <= 2, "Resample")
        clip = np.zeros((n, 2))
        clip[: min(n, len(crop))] = crop[:n]
        fade = np.sin(np.linspace(0, np.pi / 2, TICK * 2))[:, None] ** 2
        clip[: len(fade)] *= fade
        clip[-len(fade) :] *= fade[::-1]
        pos = ANCHOR + (left if name != "bed" else -40) * TICK
        s = signal()
        s[pos : pos + n] = clip
        result[name] = s
    return result


def short_checks(rng):
    q = "同じ合図音の後に、ごく短い音が追加されているのはどちらですか。A、B、同じか聞き分けられないときはS。"
    levels = [-18, -36, -54, None]
    rng.shuffle(levels)
    t = np.arange(35 * TICK) / st.RATE
    a = (0.25 * np.sin(2 * np.pi * 1830 * t) + np.sin(2 * np.pi * 425 * t)) * np.sin(np.pi * t / 0.035) ** 2
    for level in levels:
        x, y = signal(), signal()
        side = "S"
        if level is not None:
            side = rng.choice("AB")
            x[480 * TICK : 515 * TICK] += (10 ** (level / 20) * a / np.max(abs(a)))[:, None]
        yield (
            {"kind": "softCheck", "id": str(level), "key": side},
            q,
            "ABS",
            [y, x] if side == "B" else [x, y],
        )


def checks(root):
    original, _ = l.split(h.panels()["r32"]["rows"])
    for name, w in zip(("M_S0_M24", "F_S1_M105"), l.START, strict=True):
        x = l.pair(root / "control", original[name], w)[0]
        alt = l.ear.normalized(l.ear.degraded(x, l.LENGTHS), l.LENGTHS)
        yield name, [x, alt]


def prepare(root, out, seed):
    rng = random.Random(seed)
    pairs = m.select()
    batch, source = h.provenance(root / "engines", g.SUITE, "control", "NO")
    require(source["engine"]["model"]["source"] == g.PARENT, "Parent")
    inputs = [r for entry in pairs.values() for r in entry.values()]
    tracks = {g.key(r): [parts(*z) for z in b.timeline(batch, r)] for r in inputs}
    mixed = list(checks(root))
    require(source == h.provenance(root / "engines", g.SUITE, "control", "NO")[1], "Engine")
    out.mkdir(parents=True)
    sessions, answers = {}, {}
    strata = {}
    for ped in (False, True):
        keys = [k for k, z in pairs.items() if bool(z["P"]["pedal"]) == ped]
        rng.shuffle(keys)
        for i, pos in enumerate("AB"):
            strata[ped, pos] = keys[4 * i : 4 * i + 4]
    for j, mode in enumerate(WINDOWS):
        for rev in (0, 1):
            queues = [[], []]
            for (_, pos), keys in strata.items():
                correct = g.choice.reverse(pos) if rev else pos
                for key, start in zip(keys, g.choice.balanced(4, rng), strict=True):
                    for items, dyn in zip(queues, "PF" if start == "A" else "FP", strict=True):
                        label = g.key(pairs[key][dyn])
                        pair = [a[mode] for a in tracks[label]]
                        record = {
                            "kind": "primary",
                            "mode": "A",
                            "window": mode,
                            "id": label,
                            "midi": key,
                            "key": correct,
                            "order": rev,
                        }
                        items.append((record, Q, "AB", pair if correct == "A" else pair[::-1]))
            for i, items in enumerate(queues):
                code = f"j{91 + 4 * j + 2 * rev + i}"
                for (name, duo), side in zip(mixed, g.choice.balanced(2, rng), strict=True):
                    items.append(
                        (
                            {"kind": "control", "id": name, "key": side},
                            l.QUESTION,
                            "AB",
                            duo if side == "A" else duo[::-1],
                        )
                    )
                rng.shuffle(items)
                require(len(items) == 18, "Allocation")
                sessions[code], answers[code] = st.pack(
                    out, code, [*st.screens(rng), *items, *short_checks(rng)]
                )
    p.write_new(out / "qualify.json", answers)
    scripts = (
        __file__,
        HERE / "plan.md",
        m.__file__,
        b.__file__,
        g.__file__,
        h.__file__,
        l.__file__,
        l.ear.__file__,
        l.booth.__file__,
        st.__file__,
        g.choice.__file__,
        Path(st.__file__).with_name("LONG.md"),
    )
    p.write_new(
        out / "sealed.json",
        {
            "id": "R56a",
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
