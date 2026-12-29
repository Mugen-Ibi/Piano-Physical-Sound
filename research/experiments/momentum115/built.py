"""R116. Check the R115 projection against the actual build and its own onset."""
import argparse
from pathlib import Path

import numpy as np
from research.framework.native import Engine
from . import project


def run(library, captures, root, out):
    rows, bank = project.load(root, captures)
    errors = {}
    sq = []
    offsets = []
    with Engine(library, 48000) as n:
        for name, k, v, path, expected in rows:
            if expected and project.simulate.field.sha(path) != expected:
                raise ValueError("source mismatch")
            rate, audio = project.simulate.field.read(path)
            f = 440*2**((k-69)/12)
            target, _ = project.features(audio, rate, f)
            variants = project.project(k, v, bank[k, v])
            x = n.tone(k, v, .5)
            sq.append(np.mean((variants[1] - x)**2))
            a, on1 = project.features(variants[0], 48000, f)
            b, on2 = project.features(x, 48000, f)
            offsets.append(np.subtract(on2, on1))
            errors[name, k, v] = np.stack([a, b]) - target
    print("projection errors dBFS mean, max", project.initial.db(np.array([np.mean(sq),max(sq)])))
    print("onset changed count, max shift frames (H1, wide)",
          np.count_nonzero(offsets, axis=0), np.max(np.abs(offsets), axis=0))
    if max(sq) > 1e-10:
        raise ArithmeticError("prediction failed")
    out.mkdir()
    project.report(errors, out, names=("J", "N"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("library", type=Path)
    ap.add_argument("captures", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--root", type=Path, default=project.simulate.ROOT)
    args = ap.parse_args()
    run(args.library, args.captures, args.root, args.out)
