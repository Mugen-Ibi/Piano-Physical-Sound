"""Decimal replay of the hard restrike and cap tests. No native library required."""

import csv
from decimal import Decimal as D, localcontext
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

SNAPSHOT = Path(__file__).resolve().parent / "measurements.zip"
EXPECTED = "6966d246670febbcedcd8909ec5982df836e91b6cf766b20f233d1d9d9fe0443"

# Scalar laws from the independent solve.py bundled in the snapshot.
zero = D(0)


def pos(x):
    return max(zero, x)


def equation(r, kind, x0):
    x0 *= 1000
    p = r.power
    q = (1 + p) / 2
    k = r.K

    def factor(x):
        return min(D("1.9"), max(D(".18"), 1 + r.hysteresis * (x - x0) / (1000 * r.dt)))

    if kind == "mid":
        return lambda x: k * pos((x + x0) / 2) ** p * factor(x)
    a = zero
    if kind == "history":
        h = r.dt * 500 * (p + 1) / r.hysteresis / (500 * (p + 1) * r.mass / k) ** (1 / (1 + p))
        e = (-h).exp()
        d = 2 * (1 - e) / (1 + e) / h
        s = pos(x0) ** q
        m = r.mem
        if s >= m / 2:
            m = s + (m - s) * (-h / 2).exp()
        elif s <= m / 2 * (-h / 4).exp():
            m *= (-h / 4).exp()
        else:
            m = s + s * (-h / 2).exp() * (m / (2 * s)) ** 2
        a = m * d / (1 + d)
        k *= 1 + d

    def energy(x):
        return k * pos(pos(x) ** q - a) ** 2 / (1 + p)

    u0 = energy(x0)

    def load(x):
        f = (energy(x) - u0) / (x - x0) if x != x0 else k * pos(pos(x) ** q - a) * pos(x) ** (q - 1)
        return f if kind == "history" else f * factor(x)

    return load


def bisect(load, free, c):
    assert c > 0

    def g(f):
        return load(1000 * (free - c * f)) - f

    l, u = zero, D(950)
    if g(l) <= 0:
        return l
    if g(u) >= 0:
        return u
    for _ in range(74):
        mid = (l + u) / 2
        if g(mid) > 0:
            l = mid
        else:
            u = mid
    return (l + u) / 2


def examine(r, label):
    model = "mid" if label == "control" else "history" if label.endswith("3") else "secant"
    load = equation(r, model, r.x0)
    root = bisect(load, r.free, r.C)
    predicted = r.free - r.C * r.applied
    actual = r.x1 - r.y1
    residual = load(1000 * (r.free - r.C * r.solver)) - r.solver
    return dict(
        root=root,
        error=r.solver - root,
        residual=residual,
        boundedResidual=min(zero, residual) if r.solver == 950 else residual,
        roundedResidual=load(1000 * predicted) - r.applied,
        actualResidual=load(1000 * actual) - r.applied,
        position=actual - predicted,
        projection=actual - r.stored,
        predicted=predicted,
        actual=actual,
        midSame=bisect(equation(r, "mid", r.x0), r.free, r.C) if r.midi == 51 else "",
        midOldC=bisect(equation(r, "mid", r.x0), r.free, r.oldC) if r.midi == 51 else "",
        midLegacy=bisect(equation(r, "mid", r.oldX0), r.oldFree, r.oldC) if r.midi == 51 else "",
    )


def verify():
    if hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError("Changed snapshot")
    with ZipFile(SNAPSHOT) as f, localcontext() as ctx:
        ctx.prec = 48
        for name, expected in json.loads(f.read("sha256.json")).items():
            if hashlib.sha256(f.read(name)).hexdigest() != expected:
                raise ValueError(name)

        def read(name):
            return csv.DictReader(f.read("evidence/" + name).decode("ascii").splitlines())

        all_rows = iter(read("all.csv"))
        total = 0
        for key in ("control", "A1", "B1", "A3", "B3"):
            for width in ("sse", "avx"):
                count, cap = 0, 0
                for item in read(f"{key}-{width}.csv"):
                    count += 1
                    values = {k: D.from_float(float(v)) for k, v in item.items()}
                    r = SimpleNamespace(**values)
                    row = next(all_rows)
                    if (row["model"], row["width"], int(row["midi"]), int(row["i"])) != (
                        key,
                        width,
                        r.midi,
                        r.i,
                    ):
                        raise ValueError("Trial order changed")
                    check = examine(r, key)
                    for k, v in check.items():
                        if (not row[k] if v != "" else bool(row[k])) or (
                            v != "" and float(v) != float(row[k])
                        ):
                            raise ValueError((key, width, r.midi, r.i, k, v, row[k]))
                    if (r.solver == 950) != (check["root"] == 950):
                        raise ValueError("Saturation mismatch")
                    cap += int(r.solver == 950)
                    total += 1
                if count != 130 or cap == 0:
                    raise ValueError("Missing strikes")
        if next(all_rows, None) is not None or total != 1300:
            raise ValueError("Wrong number of samples")
        return total


if __name__ == "__main__":
    print("Decimal roots, saturated points and positions matched", verify())
