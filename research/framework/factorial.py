"""Contrasts within a complete binary factorial design, along axis zero."""

from itertools import permutations

import numpy as np


def decompose(values):
    """Keep all observations separate. Bit j labels the j-th intervention."""
    x = np.asarray(values, dtype=np.float64)
    if x.ndim == 0 or len(x) not in (2, 4, 8, 16) or not np.isfinite(x).all():
        raise ValueError("Expected a complete set of up to four binary effects")
    bits = [1 << i for i in range(len(x).bit_length() - 1)]
    marginal = np.zeros((len(bits), *x.shape[1:]))
    orders = 0
    for path in permutations(range(len(bits))):
        mask = 0
        for i in path:
            after = mask | bits[i]
            marginal[i] += x[after] - x[mask]
            mask = after
        orders += 1
    marginal /= orders
    total = x[-1] - x[0]
    np.testing.assert_allclose(marginal.sum(axis=0), total, rtol=1e-12, atol=1e-11)
    singles = x[bits] - x[0]
    pairs = {}
    for i, a in enumerate(bits):
        for j, b in enumerate(bits[:i]):
            other = [k for k in range(len(x)) if not k & (a | b)]
            values = [x[k | a | b] - x[k | a] - x[k | b] + x[k] for k in other]
            pairs[j, i] = np.mean(values, axis=0)
    return {"total": total, "single": singles, "mean": marginal, "pair": pairs}
