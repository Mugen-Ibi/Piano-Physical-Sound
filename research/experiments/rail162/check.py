"""Check both sides of the old neutral boundary, including moving CC64 targets."""

import argparse
import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release152"))
from probe import db, run


def compare(rate, k, cc, when, off=0.2):
    q = round(rate * off)

    def one(v, shift):
        seq = [
            (0, 1, k, 80),
            (0, 3, 64, cc),
            (q, 2, k, v),
            (q + when + shift, 3, 64, 0),
        ]
        return run(seq, q + round(rate * 0.3), rate=rate, k=k)[q:]

    a, b, c = one(63, 0), one(64, 0), one(64, 1)
    return db(a - b), db(b - c), db(b)


def measure(old, new):
    inputs = set()
    for p in (old, new):
        with open(p, encoding="utf8", newline="") as f:
            for row in csv.DictReader(f):
                if int(row["rv"]) == 64:
                    inputs.add(tuple(int(row[k]) for k in ("rate", "k", "cc", "at")))
    for k in (29, 60, 83):
        for cc in (0, 16, 20, 96, 101, 102, 127):
            for ms in (0, 1, 4, 12, 21):
                inputs.add((48000, k, cc, 48 * ms))
    tests = []
    for r, k, c, t in sorted(inputs):
        tests.append((*compare(r, k, c, t), r, k, c, t))
    print("checked", len(tests))
    for pos in (0, 1):
        print(
            "63/64" if not pos else "standard one sample",
            "worst",
            max(tests, key=lambda x: x[pos]),
            "median",
            np.median([x[pos] for x in tests]),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    a = p.parse_args()
    measure(a.before, a.after)
