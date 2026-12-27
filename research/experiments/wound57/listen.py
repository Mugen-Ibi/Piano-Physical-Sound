"""R57d-i. Onset-anchored listening across the two unison architectures."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import anchored as a

from . import model

MODES = {code: (("full" if i < 3 else "wide"), "BCD"[i % 3], 107 + 2 * i) for i, code in enumerate("defghi")}


def groups(root, candidate):
    data = a.rows_for(root, model.SUITE, ("control", candidate))
    base, trial = (pair[0] for pair in data.values())
    result = []
    for key in (30, 36, 42):
        names = [x["id"] for x in base.values() if x["style"] == "NO" and x["keys"][0] in (key, key + 3)]
        skip = key == 42 and candidate == "wide"
        a.require(
            len(names) == 6 and all((base[n]["synth"] == trial[n]["synth"]) == skip for n in names), "Course"
        )
        if not skip:
            result.append(("first", 0.0, names))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("test", choices=MODES)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    candidate, mode, index = MODES[args.test]
    a.pairs(
        args.root,
        args.out,
        args.seed if args.seed is not None else secrets.randbits(128),
        model.SUITE,
        candidate,
        mode,
        "R57" + args.test,
        index,
        groups(args.root, candidate),
        (
            __file__,
            model.__file__,
            Path(__file__).with_name("listen.md"),
            Path(__file__).with_name("select.md"),
        ),
    )
