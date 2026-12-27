"""Use the frozen m101 protocol for the single movement-derived performance."""

import argparse
import secrets
from pathlib import Path

from . import clips, panels


def prepare(out, first, seed):
    # Extend the path registry just for this process. Preserve the identities
    # of the original protocols, including their source-file hashes.
    registry, editions = clips.ARTISTS, panels.ARTISTS
    try:
        clips.ARTISTS = (*registry, "motion")
        panels.ARTISTS = ("motion",)
        panels.prepare(out, "DEMO07-" + out.name, "m", first, seed)
    finally:
        clips.ARTISTS, panels.ARTISTS = registry, editions


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("out", type=Path)
    a.add_argument("first", type=int, choices=[113, 115])
    a.add_argument("--seed", type=int)
    opt = a.parse_args()
    prepare(opt.out, opt.first, opt.seed if opt.seed is not None else secrets.randbits(128))
