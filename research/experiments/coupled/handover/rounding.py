"""Four bracket choices per state. Always verify signs and ties on a binary integer grid."""

import numpy as np

LABELS = ("N", "T", "P", "R")
CORNERS = ((0, 0), (0, 1), (1, 0), (1, 1))


def bracket(a):
    near = np.asarray(a, dtype=np.float32)
    if not np.isfinite(near).all():
        raise ValueError("Out of single-precision range")
    with np.errstate(under="ignore"):
        lower = np.where(near > a, np.nextafter(near, np.float32(0.0)), near)
        upper = np.where(near < a, np.nextafter(near, np.float32(np.inf)), near)
    if not (np.isfinite(upper).all() and (lower <= a).all() and (upper >= a).all()):
        raise ValueError("Invalid brackets")
    return near.astype(float), lower.astype(float), upper.astype(float)


def exact(row):
    # Every denominator is a power of two. Both coordinates must use one denominator.
    pairs = [v.as_integer_ratio() for v in row]
    d = max(q for _, q in pairs)
    x, y, a, b, c, e = (p * (d // q) for p, q in pairs)
    base = x * x + y * y
    nearest, largest, signs = None, None, 0
    for i, (u, v) in enumerate(((a, c), (a, e), (b, c), (b, e))):
        r = u * u + v * v
        if r <= base:
            signs |= 1 << i
            distance = (u - x) ** 2 + (v - y) ** 2
            if nearest is None or distance < nearest[0]:
                nearest = distance, i
            if largest is None or r > largest[0]:
                largest = r, i
    return nearest[1], largest[1], signs


def delta(x, v, q, w):
    return (q - x) * (q + x) + (w - v) * (w + v)


def choices(x, v):
    if x.shape != v.shape or x.ndim != 1 or len(x) == 0:
        raise ValueError("Expected nonempty coordinate pairs")
    ax, av = abs(x), abs(v)
    nx, lx, hx = bracket(ax)
    nv, lv, hv = bracket(av)
    u = np.stack([lx, lx, hx, hx])
    w = np.stack([lv, hv, lv, hv])
    diff = delta(ax, av, u, w)
    distance = (u - ax) ** 2 + (w - av) ** 2
    inside = diff <= 0
    p = np.where(inside, distance, np.inf).argmin(axis=0)
    r = np.where(inside, diff, -np.inf).argmax(axis=0)
    signs = np.sum(inside * np.array([1, 2, 4, 8])[:, None], axis=0)
    integers = np.array([exact(row) for row in np.column_stack((ax, av, lx, hx, lv, hv)).tolist()])
    counts = {
        label: int((integers[:, i] != f).sum())
        for i, (label, f) in enumerate((("P", p), ("R", r), ("inside", signs)))
    }
    # Prefer exact comparisons, retaining any tie or admissibility disagreements.
    selected = np.arange(len(x))

    def restore(a, b):
        return np.copysign(a, x), np.copysign(b, v)

    def take(i):
        return restore(u[i, selected], w[i, selected])

    return {
        "N": restore(nx, nv),
        "T": restore(lx, lv),
        "P": take(integers[:, 0]),
        "R": take(integers[:, 1]),
    }, counts


def errors(x, v, m, proj, initial, q, w):
    dx, dv = q - x, w - v
    rr = x * x + v * v
    tangential = np.divide((x * dv - v * dx) ** 2, rr, where=rr != 0, out=np.zeros_like(x))
    weight = m * (0.5 / initial)

    def norm(a):
        return float(np.sqrt(np.sum(weight * a)))

    energy = delta(x, v, q, w)
    return {
        "energy": float(np.sum(weight * energy)),
        "position": float(np.sum(proj * dx)),
        "state": norm(dx * dx + dv * dv),
        "tangent": norm(tangential),
        "changed": int(((dx != 0) | (dv != 0)).sum()),
        "grows": int((energy > 0).sum()),
    }
