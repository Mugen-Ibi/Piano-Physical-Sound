"""Compare the R128 C++ tables with the original R103 probe, without rendering."""
from itertools import product
from pathlib import Path
import sys

import numpy as np

from research.experiments.scale122.geometry import key, length, diameter


RATES = (48000, 96000)
KEYS = np.arange(81, 109)[:, None]
MID = slice(19, 80)
METRICS = ("F1", "at_12ms", "bridge")


def check(ok, what):
    if not np.all(ok):
        raise ValueError(what)


def read(folder, file, groups):
    ref = file == "ref"
    # Explicit text for geometry. The string J alone is a valid complex number.
    types = ["i4", "U1", "i4" if ref else "U1", "i4", "i4"] + ["f8"]*(15 if ref else 16)
    a = np.genfromtxt(folder / (file + ".csv"), delimiter=",", names=True,
                      dtype=",".join(types), encoding="utf-8-sig", loose=False)
    check(len(a) == len(groups)*2*2*28*127, file + " row count")
    for name in a.dtype.names:
        if name not in ("law", "geometry"):
            check(np.isfinite(a[name]), file + " nonfinite " + name)
    if ref:
        check(a["short"] == 0, "R103 changed strike point")
    rows = {}
    for g, law, rate in product(groups, "JL", RATES):
        mask = (a["law"] == law) & (a["rate"] == rate)
        if not ref:
            mask &= a["geometry"] == g
        x = a[mask].reshape(28, 127)
        tag = g, law, rate
        check(x["midi"] == KEYS, tag)
        check(x["command"] == np.arange(1, 128), tag)
        check(np.diff(x["launch"]) > 0, tag)
        rows[tag] = x
    return rows


def validate(rows, ref):
    # Independently verify the two ends of each scale and the contact factor.
    old = np.array([key(int(k))[0] for k in KEYS[:, 0]])[:, None]
    new = np.array([length(k) for k in KEYS[:, 0]])[:, None]
    d = np.array([diameter(k) for k in KEYS[:, 0]])[:, None]
    base = rows["J", "J", 48000]
    for (g, law, rate), x in rows.items():
        if g == "J":
            control = ref[g, law, rate]
            for name in ("peak", "F1", "impulse", "rebound", "at_12ms", "phi", "K"):
                check(np.isclose(x[name], control[name], rtol=1e-8, atol=0), "R103 " + name)
        for name in ("launch", "point"):
            check(x[name] == base[name], name)
        target = rows["J", law, 48000]
        check(x["power"] == target["power"], "power")
        check(np.isclose(x["K"]/x["hammer"], target["K"]/target["hammer"],
                         rtol=5e-7, atol=0), "rigid K/M")
        mass = .0112 - 6.2348e-5*(KEYS-20) if g == "I" else base["hammer"]
        check(np.isclose(x["hammer"], mass, rtol=2e-7, atol=0), "hammer")
        check(np.isclose(x["length"], old if g == "J" else new, rtol=2e-6), "length")
        if g != "J":
            check(np.isclose(x["modal"], 7850*np.pi*d*d*new/8, rtol=2e-6, atol=0), "modal")
            check(x["Z"] == rows["M", "J", 48000]["Z"], "Z")
        width = old if g in "JM" else new
        factor = (np.sinc(.003/(2*new))**2 if g in "HI" else
                  np.exp(-.5*(np.pi*.008/width)**2))
        check(np.isclose(x["phi"], np.sin(np.pi*x["point"])*factor, rtol=1e-6), "phi")
        check(x["bridge"] <= 3*x["Z"]*x["at_12ms"]*(1+1e-10), "coherent sum")
        check(x["F1"] <= x["impulse"]*(1+1e-10), "force spectrum")
    print("R103 normal J/L matched 14224 strikes. R128 checked 71120 strikes.")


def db(x):
    return 20*np.log10(np.maximum(x, np.finfo(float).tiny))


def report(rows):
    for g, law in product("JMDHI", "JL"):
        previous = {}
        for rate in RATES:
            x, same, old = (rows[group, felt, rate] for group, felt in ((g, law), (g, "J"), ("J", "J")))
            bad = ((x["peak"] >= 950) | (x["peak"] <= 0) | (x["remaining"] != 0)
                   | (x["rebound"] <= 0) | (x["rebound"] >= x["launch"]))
            print(f"{g}/{law} {rate} peak_N={x['peak'].max():.4f} failed={bad.sum()}")
            rejected = bad.any()
            for name in METRICS:
                level = db(x[name])
                step = np.diff(level)
                delta = level[:, MID] - db(same[name][:, MID])
                prior = level[:, MID] - db(old[name][:, MID])
                masks = (step < -.5, delta < -12, prior < -12)
                rejected |= any(mask.any() for mask in masks) or (x[name] <= 0).any()
                worst = np.unravel_index(delta.argmin(), delta.shape)
                print(f"  {name} rev/matched/old", *(m.sum() for m in masks),
                      f"median_matched/old={np.median(delta):.3f}/{np.median(prior):.3f}",
                      f"worst_step={step.min():.3f} worst_matched={delta.min():.3f}",
                      f"at {81+worst[0]}/{20+worst[1]}", end="")
                if rate == 96000:
                    print(" both", *((m & p).sum() for m, p in zip(masks, previous[name])), end="")
                print()
                previous[name] = masks
                if g == "J" and name == "at_12ms":
                    expected = (0, 0) if law == "J" else ((150, 1375) if rate == 48000 else (155, 1379))
                    check(tuple(m.sum() for m in masks[:2]) == expected, "R103 published counts")
            print("  REJECT" if rejected else "  clear at this rate")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    rows = {}
    for file, groups in (("J", "J"), ("M", "M"), ("D", "DHI")):
        rows.update(read(folder, file, groups))
    validate(rows, read(folder, "ref", "J"))
    report(rows)
