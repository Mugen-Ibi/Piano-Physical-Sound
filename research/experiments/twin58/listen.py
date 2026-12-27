"""R58d-i. Reuse the fixed 12 R57g-i performances and original listening horizon."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import anchored as a

from . import model

MODES = {letter: ("low" if i < 3 else "high", "BCD"[i % 3], 125 + 2 * i) for i, letter in enumerate("defghi")}


def groups(root, candidate):
    models = a.rows_for(root, model.SUITE, ("control", candidate))
    base, variant = (entry[0] for entry in models.values())
    result = []
    for lo in (30, 36):
        names = [r["id"] for r in base.values() if r["style"] == "NO" and r["keys"][0] in (lo, lo + 3)]
        a.require(len(names) == 6 and all(base[n]["synth"] != variant[n]["synth"] for n in names), "Tuning")
        result.append(("first", 0.0, names))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("test", choices=MODES)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    candidate, mode, first = MODES[args.test]
    a.pairs(
        args.root,
        args.out,
        args.seed if args.seed is not None else secrets.randbits(128),
        model.SUITE,
        candidate,
        mode,
        "R58" + args.test,
        first,
        groups(args.root, candidate),
        (__file__, model.__file__, Path(__file__).with_name("select.md")),
    )
