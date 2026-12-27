"""R54e/f. Check the air-delay-only path at the first strike."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import performances as v
from research.experiments.window53 import panel

from . import model

HERE = Path(__file__).resolve().parent
MODES = {"B": ("R54e", 75), "C": ("R54f", 77)}


def groups(root):
    a, b = [v.selected(root, model.SUITE, key)[0] for key in ("control", "legacyAir")]
    names = []
    for pedal in (False, True):
        selected = [
            r["id"] for r in panel.selected() if panel.key(r).startswith("F") and bool(r["pedal"]) == pedal
        ]
        names.append(("first", -0.04, selected))
    more = []
    for n in (2, 3, 4, 7):
        more.append(
            next(
                k
                for k, r in a.items()
                if r["style"] == f"P{n}"
                and not r["flags"]
                and max(r["velocities"]) >= 92
                and b[k]["offsets_ms"] == r["offsets_ms"]
            )
        )
    names.append(("first", -0.04, more))
    v.require(all(len(ids) == 4 for _, _, ids in names), "Groups")
    return names


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("mode", choices=MODES)
    q.add_argument("root", type=Path)
    q.add_argument("out", type=Path)
    q.add_argument("--seed", type=int)
    z = q.parse_args()
    study, index = MODES[z.mode]
    v.prepare(
        z.root,
        z.out,
        z.seed if z.seed is not None else secrets.randbits(128),
        model.SUITE,
        "legacyAir",
        z.mode,
        study,
        index,
        groups(z.root),
        (__file__, model.__file__, panel.__file__, HERE / "listen.md", Path(v.__file__).with_name("LONG.md")),
    )
