"""Rebuild the same numerical observer on both SIMD paths of the three DG models."""

import argparse
from pathlib import Path

from research.experiments.twin58.check import RECIPE
from research.framework import observation as obs
from research.framework import provenance as p

from .model import HERE, SUITE


def check(root, out, verify):
    libs, ids = SUITE.instruments(root / "engines")
    for name in tuple(libs)[1:]:
        macro = name.upper() + "59"
        code = (HERE / "test.cpp").read_bytes()
        sources = {
            "CMakeLists.txt": RECIPE.replace(b"CheckTwin", b"SplitWork")
            + f"add_compile_definitions({macro})\n".encode(),
            "probe.cpp": code,
            "oracle.h": (HERE / "oracle.h").read_bytes(),
            "fixed.h": (HERE / "fixed.h").read_bytes(),
        }
        path = out / name
        args = (
            root / "engines" / name,
            path,
            (*SUITE.files, __file__, HERE.parent / "twin58/check.py"),
            sources,
            b"",
            "R59d",
            {"four": ["four.txt"], "eight": ["eight.txt"]},
        )
        if not verify:
            obs.run(*args, jobs=2)
        obs.verify(*args)
        report = path / "four.txt"
        if report.read_bytes() != (path / "eight.txt").read_bytes():
            raise ValueError(f"SIMD {name}")
        lines = report.read_text(encoding="utf8").splitlines()
        print(name, p.digest(report))
        for line in lines:
            if line.startswith(("counter", "rate=", "turn")):
                print(line)
    if SUITE.instruments(root / "engines")[1] != ids:
        raise ValueError("Build changed")


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--verify", action="store_true")
    opts = a.parse_args()
    check(opts.root, opts.out, opts.verify)
