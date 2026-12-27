"""R55b-f, exposure-driven selection. Both synths use the parent onset."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import anchored as a
from research.experiments.window53 import panel

from . import model

HERE = Path(__file__).resolve().parent
MODES = {
    "b": ("longer", "B", 81),
    "c": ("longer", "C", 83),
    "d": ("railOnly", "B", 85),
    "e": ("railOnly", "C", 87),
    "f": ("longer", "D", 89),
}


def groups(root):
    rows = panel.selected()
    data = a.rows_for(root, model.SUITE, ("control", "longer"))
    base, change = [x[0] for x in data.values()]
    weak = [r for r in rows if panel.key(r)[0] == "P"]
    subsets = [[r["id"] for r in weak if bool(r["pedal"]) == ped] for ped in (False, True)]
    subsets.append(
        [
            k
            for k, x in base.items()
            if x["style"] == "NO"
            and panel.key(x)[0] == "P"
            and not x["flags"]
            and x not in weak
            and change[k]["offsets_ms"] != x["offsets_ms"]
        ]
    )
    a.require(all(len(z) == 4 for z in subsets), "Expected four in each")
    return [("first", -0.04, z) for z in subsets]


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("trial", choices=MODES)
    q.add_argument("root", type=Path)
    q.add_argument("out", type=Path)
    q.add_argument("--seed", type=int)
    args = q.parse_args()
    variant, mode, index = MODES[args.trial]
    a.pairs(
        args.root,
        args.out,
        args.seed if args.seed is not None else secrets.randbits(128),
        model.SUITE,
        variant,
        mode,
        "R55" + args.trial,
        index,
        groups(args.root),
        (__file__, model.__file__, panel.__file__, HERE / "listen.md"),
    )
