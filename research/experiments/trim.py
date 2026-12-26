"""Frozen R32 treatments. See docs/rd07/trim-plan.md for selection rules."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import math

from research.framework.variant import Edit, build, verify

REV = "aaebd9c90c5055c981a6099324854b6dfb72583a"
HEADER = "parameters/regulation.h"
BASE = "        float level = curve(k, {.146f, .183f, .186f, .225f, .265f, .23f, .21f, .163f, .14f});\n"
M = "        level *= curve(k, {.87f, .83f, .90f, .89f, 1.25f, 1.07f, .72f, .385f, .26f});\n"
V = "        float voicing = curve(k, {1.3f, -.3f, -1.1f, -1.2f, .1f, 6.8f, 7.2f, 9.6f, 9.6f});\n"
ZERO = "        float voicing = 0;\n"
LOCAL = """        if (k == 91 || k == 105)
            voicing -= k == 91 ? 1.35f : 1.1f;
        if (k == 92 || k == 104)
            voicing += 1.1f;
"""
VARIANTS = ("base", "smooth", "noM", "noV", "noMV", "simple", "log")


def knots(line):
    return [float(x.strip().removesuffix("f")) for x in line.split("{")[1].split("}")[0].split(",")]


def edits(name):
    if name not in VARIANTS:
        raise ValueError(name)
    changes = []
    if name == "smooth":
        changes.append(Edit(HEADER, LOCAL, ""))
    if name in ("noV", "noMV", "simple", "log"):
        changes.append(Edit(HEADER, V, ZERO))
    if name in ("noM", "noMV"):
        changes.append(Edit(HEADER, M, ""))
    if name in ("simple", "log"):
        values = [a * b * 2**(c / 6.0206) for a, b, c in zip(knots(BASE), knots(M), knots(V), strict=True)]
        if name == "log":
            values = [math.log2(x) for x in values]
        expr = "curve(k, {" + ", ".join(f"{x:.9f}f" for x in values) + "})"
        if name == "log":
            expr = "std::exp2(" + expr + ")"
        changes.append(Edit(HEADER, BASE+M, "        float level = " + expr + ";\n"))
    return changes


def compile_one(root, name):
    directory = root/name
    build(directory, REV, edits(name))
    return verify(directory)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--names", choices=VARIANTS, nargs="+", default=VARIANTS)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    args = parser.parse_args()
    with ThreadPoolExecutor(args.parallel) as pool:
        for result in pool.map(lambda name: compile_one(args.root, name), args.names):
            print(result, flush=True)
