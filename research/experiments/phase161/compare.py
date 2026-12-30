"""R161. The definitions of the splits and clocks are in plan.md."""

import csv
import sys

import numpy as np


def load(path):
    with open(path, encoding="utf8") as f:
        return {
            (r["source"], int(r["k"]), int(r["v"]), r["kind"], r["clock"], int(r["win"])): r
            for r in csv.DictReader(f)
        }


def group(a, s, lo=100, hi=108, strong=True):
    return sorted(
        (k, v)
        for x, k, v, g, c, w in a
        if x == s and lo <= k <= hi and (v >= 100) == strong and (g, c, w) == ("mic", "H1", 6)
    )


def series(a, s, keys, g="mic", clock="H1", w=6):
    return np.array(
        [
            [
                float(a[s, k, v, g, clock, w][n])
                for n in ("depth", "left", "right", "band_to_h", "midweight", "peak_ms", "minimum")
            ]
            for k, v in keys
        ]
    )


def show(a, b, s, *args):
    keys = group(a, s, *args)
    if not keys:
        return
    print(s, args, len(keys), "D, both; MAE depth, K/H, weight, peak; tMin, tPeak")
    t = series(a, s, keys)
    for g in ["mic", "J", "F", "S", "C"]:
        z = series(a if g == "mic" else b, s, keys, g)
        print(
            g,
            round(np.median(z[:, 0]), 2),
            np.sum(np.all(z[:, 1:3] > 0, 1)),
            *np.round(np.mean(abs(z - t), 0)[[0, 3, 4, 5]], 2),
            *np.median(z[:, [6, 5]], 0),
        )


if __name__ == "__main__":
    a, b = map(load, sys.argv[1:])
    assert len(a) == 7068 and len(b) == 7440
    assert all(row == a[key] for key, row in b.items() if key[3] == "J")
    for name in ["BiVib", "Plath", "Iowa"]:
        show(a, b, name)
    show(a, b, "BiVib", 89, 99)
    show(a, b, "Plath", 89, 99)
    show(a, b, "BiVib", 100, 108, False)
    show(a, b, "BiVib", 89, 99, False)
