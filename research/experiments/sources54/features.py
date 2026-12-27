"""Matched first-wavefront analysis. Preserve the time reference when removing paths."""

import argparse
from pathlib import Path

import numpy as np

from . import render as v

p, h, require = v.p, v.h, v.require
RATE = v.RATE
START = -v.FIRST
SLOPES = ((0, 5), (5, 10), (10, 20), (20, 30), (30, 100), (100, 160), (160, 260))
CONTROL = "17045bf33232869f2a3d246da92a07659eae5ffe254cbe08a0b61c149490e01e"


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-24))


def section(x, a, b):
    return x[START + round(48 * a) : START + round(48 * b)]


def power(x, a, b):
    return np.mean(section(x, a, b) ** 2)


def ramp(x):
    y = x.copy()
    y[START : START + 96] *= np.linspace(0, 1, 96)[:, None]
    return y


def energy(x, t=0):
    return db(np.asarray([power(x, a + t, b + t) for a, b in SLOPES]))


def level(x):
    a = energy(x)
    return a - a[4]


def quantiles(x):
    # Residual noise is estimated 100 to 50 ms before the detected onset.
    floor = power(x, -100, -50)
    # Two-sample resolution is unnecessary. Work in 0.5 ms steps.
    a = section(x, -30, 80).reshape(-1, 24, 2)
    y = np.mean(a * a, axis=(1, 2))
    u = np.maximum(y - floor, 0.0)

    def reach(c):
        valid = np.flatnonzero(y > max(c * y.max(), floor * 10))
        return float(valid[0] * 0.5 - 30) if len(valid) else None

    total = u.cumsum()
    q = np.interp(np.array([0.05, 0.25, 0.50]) * total[-1], total, np.arange(1, len(u) + 1) * 0.5) - 30
    return {
        "peakFractions": [reach(v) for v in (0.001, 0.004, 0.04, 0.25)],
        "energyTimes": q.tolist(),
        "floor": float(db(floor)),
    }


def stereo(x, begin=0, end=10):
    r = section(x, begin, end)
    side = 0.5 * (r[:, 0] - r[:, 1])
    mid = 0.5 * (r[:, 0] + r[:, 1])
    f = np.fft.rfftfreq(2048, 1 / RATE)
    band = (f > 1500) & (f < 8500)
    w = np.fft.rfft(r * np.hanning(len(r))[:, None], 2048, axis=0)
    z = w[:, 0] * w[:, 1].conj()
    z = np.where(band, z, 0j)
    mag = np.abs(z)

    def phase(weight):
        scale = mag**weight
        normalized = z / np.maximum(mag, 1.0e-30) * scale
        y = abs(np.fft.irfft(normalized, 2048)[np.arange(-32, 33)] * 1024 / max(scale[band].sum(), 1.0e-30))
        return [float(y[32]), float(y.max()), int(y.argmax()) - 32]

    return {
        "phat": phase(0.0),
        "weighted": phase(0.5),
        "width": float(db(np.mean(side**2)) - db(np.mean(mid**2))),
    }


def metrics(x):
    y = ramp(x)
    return {
        "power": energy(x).tolist(),
        "level": level(x).tolist(),
        "faded": level(y).tolist(),
        "early": stereo(y),
        "next": stereo(y, 10, 30),
        "held": stereo(y, 300, 320),
        "shift": [(q - q[4]).tolist() for q in (energy(x, t) for t in (-2.0, 2.0))],
        "onset": quantiles(x),
    }


def bank(root):
    f = root / "sources.json"
    require(p.digest(f) == CONTROL, "R54b artifact")
    a = h.read(f)
    require(a["order"] == list(v.NAMES), "Components")
    for row, item in zip(a["inputs"], a["observations"], strict=True):
        path = root / (row["id"] + ".npy")
        require(item["id"] == row["id"] and p.digest(path) == item["sha256"], "Track")
        yield row, dict(zip(v.NAMES, np.load(path, allow_pickle=False), strict=True))


def table(root):
    selected = {r["id"] for r in v.g.selected()}
    for r, x in bank(root):
        s = {k: metrics(x[k]) for k in ("real", "legacy", "raw")}
        omit = {k: metrics(x["raw"] - x[k]) for k in v.BLOCKS}
        parts = {k: energy(x[k]).tolist() for k in v.BLOCKS}
        yield {
            "id": v.g.key(r),
            "panel": r["id"] in selected,
            "flags": r["flags"],
            "v": r["velocities"][0],
            "key": r["keys"][0],
            "all": s,
            "omit": omit,
            "parts": parts,
        }


def run(root, out):
    rows = list(table(root))
    data = {
        "study": "R54b-level",
        "scripts": [p.digest(s) for s in (__file__, v.__file__)],
        "input": CONTROL,
        "results": rows,
    }
    if not out.exists():
        p.write_new(out, data)
    require(h.read(out) == data, "Measurements changed")
    print(p.digest(out))
    for group in (True, False):
        for cat in "FMP":
            subset = [r for r in rows if r["id"][0] == cat and r["panel"] == group]
            for condition in ("level", "faded"):
                e = np.asarray(
                    [np.subtract(r["all"]["real"][condition], r["all"]["legacy"][condition]) for r in subset]
                )
                print(
                    group,
                    cat,
                    condition,
                    len(e),
                    np.round(np.median(e[:, :3], axis=0), 2),
                    (e[:, :3] < 0).sum(0),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.root, args.out)
