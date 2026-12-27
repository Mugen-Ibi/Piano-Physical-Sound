"""Within-key contrasts for three binary treatments in S, L, V bit order."""

from __future__ import annotations

import numpy as np

from research.framework import factorial

FACTORS = {1: "S", 2: "L", 4: "V", 3: "SL", 5: "SV", 6: "LV", 7: "SLV"}


def remaining(band, concentration):
    """dB of the complement, retaining precision as the removed share approaches one."""
    h, c = np.broadcast_arrays(np.asarray(band, float), np.asarray(concentration, float))
    if not np.isfinite([h, c]).all() or np.any(c >= 0):
        raise ValueError("The fixed bins must be a proper subset of the band")
    return h + 10 * np.log10(-np.expm1(c * (np.log(10) / 10)))


def effects(x):
    """Each row is one strike. Average over levels of factors outside the requested interaction."""
    x = np.asarray(x, float)
    if x.ndim != 2 or len(x) < 1 or x.shape[1] != 8 or not np.isfinite(x).all():
        raise ValueError("Need complete strike by treatment matrix")
    result = {}
    for mask, label in FACTORS.items():
        fixed = [k for k in range(8) if not k & mask]
        # Subtract paired cells first. This preserves exact zeros in inactive keyboard regions.
        active = [k for k in (1, 2, 4) if k & mask]
        diffs = {k: x[:, k] for k in range(8)}
        for bit in active:
            diffs = {k: diffs[k | bit] - v for k, v in diffs.items() if not k & bit}
        by_setting = np.column_stack([diffs[k] for k in fixed])
        result[label] = (by_setting.mean(axis=1), dict(zip(fixed, by_setting.T, strict=True)))
    # The older path-weighted main effects are different. Its pair differences
    # have the same estimand, with a different subtraction order.
    for (a, b), reference in factorial.decompose(x.T)["pair"].items():
        np.testing.assert_allclose(result[FACTORS[(1 << a) | (1 << b)]][0], reference, rtol=1e-12, atol=1e-11)
    return result


def describe(x):
    x = np.asarray(x, float)
    if x.ndim != 1 or len(x) < 1 or not np.isfinite(x).all():
        raise ValueError("Invalid observations")
    return {
        "min": float(x.min()),
        "median": float(np.median(x)),
        "max": float(x.max()),
        "positive": int(np.sum(x > 0)),
        "negative": int(np.sum(x < 0)),
        "zero": int(np.sum(x == 0)),
    }


def errors(y, reference, control):
    y, reference, control = (np.asarray(z, float) for z in (y, reference, control))
    if y.ndim != 1 or not len(y) or y.shape != reference.shape or y.shape != control.shape:
        raise ValueError("Need complete paired observations")
    residual = y - reference
    err, base = abs(residual), abs(control - reference)
    delta = float(np.median(err) - np.median(base))
    changes = describe(err - base)
    worst = None
    if len(y) > 1:
        worst = float(max(np.median(np.delete(err, i)) - np.median(np.delete(base, i)) for i in range(len(y))))
    return {
        "signed": describe(residual),
        "median_absolute": float(np.median(err)),
        "median_change": delta,
        "paired_change": changes,
        "worst_leave_one_out": worst,
        "pass": bool(delta <= -1 and 2 * changes["negative"] > len(y) and worst is not None and worst <= 0),
    }
