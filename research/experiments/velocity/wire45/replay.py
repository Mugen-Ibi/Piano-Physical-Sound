"""R45e. Replay the observed force independently before comparing projections."""

from __future__ import annotations

import numpy as np

from .acquire import MS, require

BANDS = ((250, 1500), (2000, 4000))
STAGES = ("shape", "loaded", "held", "tint", "coherent")


def propagate(inputs, stops):
    """One column per partial, rows normal 1-3 and lateral. Return native checks and no-loss response."""
    sizes = [len(table) for _, _, table, _, _ in inputs]
    ends = np.cumsum(sizes).tolist()
    spans = [slice(j, k) for j, k in zip([0] + ends[:-1], ends, strict=True)]
    slots = np.repeat(np.arange(len(sizes)), sizes)
    strikes = np.stack([f for _, _, _, f, _ in inputs], axis=1)
    table = np.concatenate([t for _, _, t, _, _ in inputs])
    states = np.concatenate([s for _, _, _, _, s in inputs], axis=1)
    n = len(table)
    require(strikes.dtype == table.dtype == states.dtype == np.float32, "float32 replay")
    require(stops[0] == len(strikes) and len(stops) == len(states), "replay layout")
    wires = np.repeat([m for _, m, _, _, _ in inputs], sizes)
    cv = table[:, 7:].reshape(n, 4, 2)
    c, s = cv[:, :, 0].T.copy(), cv[:, :, 1].T.copy()
    enabled = np.arange(4)[:, None] < wires
    enabled[3, :] = True
    radii = np.hypot(c.astype(float), s)
    require(np.array_equal(radii > 0, enabled) and np.max(radii) < 1, "invalid rotation")
    impulse = table[:, 1]
    mass_scale = impulse.astype(float)
    coupling = table[:, 2]
    require(np.all((coupling >= 0) & (wires * coupling < 1)), "not passive")
    b = enabled[:3] * coupling
    mix = b.astype(float)
    x = np.zeros_like(c)
    v = np.zeros_like(s)
    # Reference using rounded coefficients, complex arithmetic and matrix powers.
    rot = c.astype(complex) - 1j * s.astype(float)
    ideal = np.divide(rot, radii, out=np.zeros_like(rot), where=enabled)
    shape = np.zeros_like(rot)
    actual = np.zeros_like(rot)
    metrics = [{} for _ in spans]
    op = np.broadcast_to(np.eye(4), (n, 4, 4)).copy()
    op[:, :3, :3] -= b.T[:, :, None]
    op = op * rot.T[:, None, :]
    start = 0
    for i, stop in enumerate(stops):
        for step in range(start, stop):
            if step < len(strikes):
                force = strikes[step, slots]
                v += impulse * force
                push = 1j * (mass_scale * force)
                shape = ideal * (shape + push)
                actual = rot * (actual + push)
                actual[:3] -= mix * np.sum(actual[:3], axis=0)
            x, v = c * x + s * v, c * v - s * x
            # Sum in wire order. b=0 for any slot not in the course.
            x[:3] -= b * (x[0] + x[1] + x[2])
            v[:3] -= b * (v[0] + v[1] + v[2])
        if i:
            matrix = np.linalg.matrix_power(op, stop - start)
            actual = (matrix @ actual.T[:, :, None])[:, :, 0].T
        for a, field in ((x, 0), (v, 1)):
            observed = states[i, :, :, field].T
            if not np.array_equal(a, observed):
                loc = np.argwhere(a != observed)
                lane, col = loc[0]
                raise ValueError(
                    (
                        stop,
                        "xv"[field],
                        int(lane),
                        int(col),
                        len(loc),
                        float(a[lane, col]),
                        float(observed[lane, col]),
                    )
                )
        for sl, row in zip(spans, metrics, strict=True):
            known = x[:, sl].astype(complex) + 1j * v[:, sl].astype(float)
            denom = np.linalg.norm(known)
            require(denom > 0, "silent state")
            row[str(stop)] = float(np.linalg.norm(actual[:, sl] - known) / denom)
        start = stop
    return [shape[:, sl] for sl in spans], metrics


def ratio(table, state, tint=False, coherent=False):
    """Compare nominal overtone bands with one fixed pickup definition per mode."""
    ix = 5 if tint else 3
    a = table[:, ix].astype(float) * state[:3]
    b = table[:, ix + 1].astype(float) * state[3]
    if coherent:
        power = np.abs(a.sum(axis=0) + b) ** 2
    else:
        power = np.sum(np.abs(a) ** 2, axis=0) + np.abs(b) ** 2
    values = []
    for left, right in BANDS:
        # Never include the additional F1 motion in either definition.
        sel = (left <= table[:, 0]) & (table[:, 0] < right)
        sel[0] = False
        values.append(float(power[sel].sum()))
    require(min(values) > 0 and np.isfinite(values).all(), "empty or silent band")
    return float(10 * np.log10(values[1] / values[0]))


def features(item, shape, errors):
    (k, velocity), wires, table, force, stored = item
    native = stored[:, :, :, 0].astype(complex) + 1j * stored[:, :, :, 1].astype(float)
    delta = np.zeros_like(shape)
    delta[:wires] = delta[3] = table[:, 1].astype(float) * float(force.sum(dtype=float))
    first = ratio(table, shape)
    initial = ratio(table, native[0].T)
    windows = {}
    for j, ms in enumerate(MS[1:], 1):
        z = native[j].T
        windows[str(ms)] = {
            "shape": first,
            "loaded": initial,
            "held": ratio(table, z),
            "tint": ratio(table, z, True),
            "coherent": ratio(table, z, True, True),
        }
    return {
        "key": k,
        "velocity": velocity,
        "wires": wires,
        "partials": len(table),
        "errors": errors,
        "impulse": ratio(table, delta),
        "windows": windows,
    }


def compute(inputs):
    shapes, errs = propagate(inputs, [t * 48 for t in MS])
    return [features(*group) for group in zip(inputs, shapes, errs, strict=True)]


def contributions(a, b):
    require(a["key"] == b["key"] and (a["velocity"], b["velocity"]) == (12, 111), "unexpected comparison")
    require(abs(a["impulse"] - b["impulse"]) < 1e-10, "delta force should remove shape dependence")
    out = {}
    for ms in a["windows"]:
        d = {key: b["windows"][ms][key] - a["windows"][ms][key] for key in STAGES}
        parts = dict(zip(STAGES, np.diff([0.0, *d.values()]).tolist(), strict=True))
        require(abs(sum(parts.values()) - d["coherent"]) < 1e-10, "path identity")
        out[ms] = {"width": d, "part": parts}
    return out


def describe(values):
    x = np.asarray(values)
    return {
        "min": float(np.min(x)),
        "median": float(np.median(x)),
        "max": float(np.max(x)),
        "q25": float(np.percentile(x, 25)),
        "q75": float(np.percentile(x, 75)),
        "positive": int(np.sum(x > 0)),
        "negative": int(np.sum(x < 0)),
    }


def summarize(table):
    # Ties do not establish a uniquely dominant stage.
    groups = {}
    for low, high in ((21, 44), (45, 68)):
        by_time = {}
        for ms in MS[1:]:
            pairs = [table[str(k)][str(ms)] for k in range(low, high + 1)]
            margins = {key: 0 for key in STAGES}
            for row in pairs:
                z = sorted((abs(row["part"][k]), k) for k in STAGES)
                if z[-1][0] > max(2, z[-2][0]):
                    margins[z[-1][1]] += 1
            fields = {
                t: {key: describe([row[t][key] for row in pairs]) for key in STAGES} for t in ("width", "part")
            }
            by_time[str(ms)] = dict(
                **fields,
                count=len(pairs),
                largest=margins,
                majority=[k for k, m in margins.items() if 2 * m > len(pairs)],
            )
        groups[f"{low}-{high}"] = by_time
    return groups
