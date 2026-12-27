"""R54g. Distinguish absence of preference from exact-copy identification."""

import argparse
import secrets
from pathlib import Path

from . import listen as q

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["D"])
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    q.v.prepare(
        args.root,
        args.out,
        args.seed if args.seed is not None else secrets.randbits(128),
        q.model.SUITE,
        "legacyAir",
        "D",
        "R54g",
        79,
        q.groups(args.root),
        (
            __file__,
            q.__file__,
            q.model.__file__,
            q.panel.__file__,
            q.HERE / "ears.md",
            Path(q.v.__file__).with_name("LONG.md"),
        ),
    )
