"""Only the three divided first-pass judgments among the original studies."""

import argparse
import secrets
from pathlib import Path

from . import panels

if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("--seed", type=int)
    args = a.parse_args()
    panels.SETS["t"] = ("spindle", "steps", "tide")
    panels.prepare(
        args.out,
        "DEMO07-" + args.out.name,
        "t",
        111,
        args.seed if args.seed is not None else secrets.randbits(128),
    )
