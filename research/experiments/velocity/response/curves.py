"""R42. Estimate a command change from *only* known B1 level contrasts."""

from collections import Counter
from itertools import product

import numpy as np

KEYS = tuple(range(21, 109))
STEPS = tuple(range(12, 112, 11))
ANCHOR = STEPS.index(56)
KNOTS = (1, *STEPS, 127)


def training(cohort, key, scale):
    """Never let the test block enter a B1 training set except the self diagnostic."""
    if cohort not in ("b1", "maps") or key not in KEYS:
        raise ValueError("Invalid cohort or keyboard position")
    if scale == "self" and cohort == "b1":
        return (key,)
    block = (key - 21) // 11
    keep = [k for k in KEYS if cohort == "maps" or (k - 21) // 11 != block]
    if scale == "global":
        return tuple(keep)
    if scale == "near":
        return tuple(sorted(keep, key=lambda k: (abs(k - key), k))[:22])
    raise ValueError("Invalid training scale")


def contrasts(rows):
    # Explicitly keep real MAPS levels and all per-recording timbre measures out.
    data = {(r["key"], r["v"]): [r["real"]["level"], r["B"]["level"]] for r in rows if r["set"] == "b1"}
    if set(data) != set(product(KEYS, STEPS)) or sum(r["set"] == "b1" for r in rows) != 880:
        raise ValueError("Expected exactly one B1 observation per key and layer")
    levels = np.array([[data[k, v] for v in STEPS] for k in KEYS], dtype=np.float64)
    bad = np.argwhere(np.diff(levels, axis=1) <= 0)
    if not np.isfinite(levels).all() or len(bad):
        raise ValueError(f"Nonfinite or non-increasing observations at {bad.tolist()}")
    return levels - levels[:, ANCHOR : ANCHOR + 1]


def solve(levels, keys):
    if not keys or len(set(keys)) != len(keys) or not set(keys) <= set(KEYS):
        raise ValueError("Invalid training rows")
    y, x = np.median(levels[[k - 21 for k in keys]], axis=0).T
    if not (np.all(np.diff(x) > 0) and np.all(np.diff(y) > 0) and x[ANCHOR] == y[ANCHOR] == 0):
        raise ValueError("Non-invertible levels or missing anchor")
    knots = np.r_[1.0, np.interp(y, x, STEPS), 127.0]
    interpolated = np.interp(range(1, 128), KNOTS, knots)
    midi = np.rint(interpolated).astype(int)
    if not (midi[0] == 1 and midi[55] == 56 and midi[-1] == 127 and (np.diff(midi) >= 0).all()):
        raise ValueError("Invalid MIDI curve")
    return {
        "train": keys,
        "knots": knots.tolist(),
        "low": int(np.sum(y < x[0])),
        "high": int(np.sum(y > x[-1])),
        "ties": int(np.sum(np.diff(midi) == 0)),
        "command": midi.tolist(),
    }


def tables(rows):
    levels = contrasts(rows)
    return {
        cohort: {
            mode: {str(key): solve(levels, training(cohort, key, mode)) for key in KEYS}
            for mode in (("near", "global", "self") if cohort == "b1" else ("near", "global"))
        }
        for cohort in ("b1", "maps")
    }


def requested(tables, row):
    v = row["v"]
    if not 1 <= v <= 127:
        raise ValueError("Invalid performance velocity")
    return {tag: keys[str(row["key"])]["command"][v - 1] for tag, keys in tables[row["set"]].items()}


def describe(tables):
    def counts(by_key):
        curves = list(by_key.values())
        knots = np.asarray([r["knots"] for r in curves])
        return {
            "keys": len(curves),
            "min": knots.min(axis=0).round(5).tolist(),
            "median": np.median(knots, axis=0).round(5).tolist(),
            "max": knots.max(axis=0).round(5).tolist(),
            "ties": dict(sorted(Counter(r["ties"] for r in curves).items())),
            "low": sum(r["low"] for r in curves),
            "high": sum(r["high"] for r in curves),
        }

    return {
        cohort: {name: counts(by_key) for name, by_key in group.items()} for cohort, group in tables.items()
    }
