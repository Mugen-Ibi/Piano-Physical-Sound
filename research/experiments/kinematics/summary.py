"""Collect R35k rows. Ratios are dimensionless. No audio files."""

import json, sys, math, hashlib
from pathlib import Path
import numpy as np

out = Path(sys.argv[1])
manifest = json.loads((out / "manifest.json").read_bytes())


def read(name):
    d = out / name
    data = np.genfromtxt(d / "records.csv", names=True, delimiter=",")
    for field in data.dtype.names:
        assert np.isfinite(data[field]).all()
    assert len(data) == 12673
    F = np.fromfile(d / "force.bin", dtype="<f4")
    assert np.all((0 <= F) & (F <= 950)) and len(F) == data["n"].sum()
    waves = np.split(F, np.cumsum(data["n"].astype(int))[:-1])
    for x, w in zip(data, waves):
        z = np.flatnonzero(w)
        assert z[0] == x["first"] and z[-1] == x["last"] and w.max() == x["peak"]
        assert abs(w.sum(dtype=float) * float(np.float32(1 / x["rate"])) - x["J"]) < 1e-12
    return {
        int(rate): (
            data[(data["rate"] == rate) & (data["repeat"] == 0)],
            [waves[i] for i in np.where((data["rate"] == rate) & (data["repeat"] == 0))[0]],
        )
        for rate in np.unique(data["rate"])
    }, data[data["repeat"] == 1][0]


def l1(a, b, r, s):
    # One tick = 1/lcm(r,s) s. Integrate a constant force over every intersection.
    g = math.gcd(r, s)
    u, v = s // g, r // g
    t = np.union1d(np.arange(len(a) + 1) * u, np.arange(len(b) + 1) * v)

    def step(x, d):
        return np.append(x, 0.0)[np.minimum(t[:-1] // d, len(x))]

    return float(np.dot(np.abs(step(a, u) - step(b, v)), np.diff(t)) / (v * b.sum(dtype=float)))


def q(x):
    return np.quantile(x, [0, 0.5, 0.95, 1]).tolist()


def describe(x):
    return {
        k: float(x[k])
        for k in (
            "rate",
            "key",
            "vel",
            "soft",
            "bright",
            "v",
            "Ein",
            "E0",
            "peak",
            "J",
            "bounce",
            "work",
            "hammer",
            "wire",
            "impact",
            "loss",
            "ratio",
            "step",
            "drift",
            "res",
            "sample1",
        )
    }


def logs(x):
    return {
        k: q(x[k])
        for k in (
            "gamma",
            "res",
            "dx",
            "momentum",
            "ratio",
            "step",
            "drift",
            "work",
            "hammer",
            "wire",
            "impact",
            "loss",
            "peak",
            "J",
            "bounce",
            "dmax",
        )
    }


def count(mask):
    return int(np.sum(mask))


def check(x, target):
    bad = (
        (x["peak"] >= 950)
        | (x["endD"] > 0)
        | (x["momentum"] > 1e-5)
        | (x["dx"] > 1e-7)
        | (x["res"] > 0.001)
        | (x["ratio"] > 1.00001)
    )
    inv = {k: count(np.diff(x[k].reshape(-1, 6), axis=1) < 0) for k in ("early", "late")}
    return dict(
        n=len(x),
        bad=count(bad),
        negativeWork=count(x["work"] < 0),
        res20=count(x["res"] > 0.00002),
        stepPositive=count(x["step"] > 1e-8),
        aboveInitial=count(x["drift"] > 1e-8),
        halfError=max(abs(x["hammer"] - (2 * target - 1) * x["half"])),
        balanceError=max(abs(x["ratio"] - 1 + x["hammer"] + x["work"] + x["wire"] - x["impact"] + x["loss"])),
        wireDeficit=q(x["wire"] - x["impact"]),
        wireDominance=q(x["wire"] - x["impact"] - x["hammer"]),
        ratios=logs(x),
        inversions=inv,
        worstRatio=describe(x[x["ratio"].argmax()]),
        worstDrift=describe(x[x["drift"].argmax()]),
        worstWork=describe(x[x["work"].argmin()]),
    )


def compare(x, y, w, z, r, s):
    assert all(
        np.array_equal(x[k], y[k]) for k in ("key", "vel", "soft", "bright", "v", "m", "K", "p", "eta", "Ein")
    )
    return dict(
        L1=np.array([l1(a, b, r, s) for a, b in zip(w, z)]),
        peak=x["peak"] / y["peak"] - 1,
        J=x["J"] / y["J"] - 1,
        bounce=x["bounce"] - y["bounce"],
        dmax=x["dmax"] / y["dmax"] - 1,
        span_ms=1000 * ((x["last"] - x["first"] + 1) / r - (y["last"] - y["first"] + 1) / s),
        early_dB=10 * np.log10((x["early"] / r) / (y["early"] / s)),
        late_dB=10 * np.log10((x["late"] / r) / (y["late"] / s)),
    )


result = {"quantiles": "min median p95 max", "source": manifest, "rates": {}}
A, ar = read("end")
B, br = read("mid")
result["restrike"] = {"end": describe(ar), "mid": describe(br)}
for r in A:
    x, w = A[r]
    y, z = B[r]
    assert np.array_equal(x["Cs"], y["Cs"])
    delta = compare(y, x, z, w, r, r)
    t = result["rates"][r] = dict(
        end=check(x, 1),
        mid=check(y, 0.5),
        midVsEnd={k: q(v) for k, v in delta.items()},
        CsOverCh=q(x["Cs"] * x["m"] * r**2),
    )
    t["ranges"] = {}
    for lo, hi in [(21, 50), (51, 71), (72, 95), (96, 108)]:
        sel = (x["key"] >= lo) & (x["key"] <= hi)
        t["ranges"][lo] = dict(
            endHalf=q(x["half"][sel]),
            midBounce=q(delta["bounce"][sel]),
            midEarly=q(delta["early_dB"][sel]),
            midLate=q(delta["late_dB"][sel]),
            endWire=q((x["wire"] - x["impact"])[sel]),
            midWire=q((y["wire"] - y["impact"])[sel]),
        )
    if r != 192000:
        a = compare(x, A[192000][0], w, A[192000][1], r, 192000)
        b = compare(y, B[192000][0], z, B[192000][1], r, 192000)
        t["errorVsOwn192k"] = {
            k: dict(end=q(abs(a[k])), mid=q(abs(b[k])), worse=count(abs(b[k]) > abs(a[k]))) for k in a
        }
result["summary_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
(out / "summary.json").write_text(json.dumps(result, indent=1, allow_nan=False))
