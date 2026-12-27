"""R48d. Independent single-sound description. No realism or preference question."""

import argparse
import random
import secrets
from pathlib import Path

from research.experiments.listening import booth
from research.experiments.listening import stimuli as st

from . import listen as l

GROUPS = (
    ("first", ("M_S0_M27", "P_S0_M54", "P_S0_M69", "F_S0_M84")),
    ("first", ("M_S1_M36", "P_S1_M63", "F_S1_M75", "M_S1_M81")),
    ("last", ("F_S1_M21", "M_S0_M66", "F_S1_M72", "P_S0_M96")),
)
DESCRIBE = "この一続きの音を自由に説明してください。記述用の記号はDです。"
CHECK = "AとBのうち規則的に音が途切れている方を選んでください。"
p = l.p


def setup(root, out, seed):
    rng = random.Random(seed)
    index, _ = l.split(l.sources(root))
    sessions = {"j19": [], "j20": []}
    for window, names in GROUPS:
        order = [0, 1, 0, 1]
        rng.shuffle(order)
        for name, a in zip(names, order, strict=True):
            x = l.pair(root, index[name], window)
            for code, k in zip(sessions, (a, 1 - a), strict=True):
                record = {"id": name, "kind": "single", "source": ("r", "s")[k], "window": window}
                sessions[code].append((record, DESCRIBE, "D", [x[k]]))
    out.mkdir(parents=True)
    keys = {}
    checks = {}
    for code, trials in sessions.items():
        for key, name in zip(rng.sample("AB", 2), ("F_S1_M105", "M_S0_M24"), strict=True):
            z, _ = l.pair(root, index[name], "first")
            w = l.ear.normalized(l.ear.degraded(z, l.LENGTHS), l.LENGTHS)
            trials.append(
                ({"id": name, "kind": "control", "key": key}, CHECK, "AB", [w, z] if key == "A" else [z, w])
            )
        rng.shuffle(trials)
        keys[code], checks[code] = st.pack(out, code, [*st.screens(rng), *trials])
    p.write_new(out / "qualify.json", checks)
    scripts = [
        __file__,
        l.__file__,
        st.__file__,
        booth.__file__,
        l.h.__file__,
        l.ear.__file__,
        l.h.HERE / "open.md",
    ]
    p.write_new(
        out / "sealed.json",
        {
            "id": "R48d",
            "time": p.timestamp(),
            "seed": seed,
            "sessions": keys,
            "source": p.digest(root / "done.json"),
            "checks": p.digest(out / "qualify.json"),
            "scripts": {Path(f).relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts},
        },
    )
    print(p.digest(out / "sealed.json"))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--seed", type=int)
    args = a.parse_args()
    setup(args.root, args.out, args.seed if args.seed is not None else secrets.randbits(128))
