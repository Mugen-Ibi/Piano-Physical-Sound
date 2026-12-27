"""R54b follow-up. Inspect the early high bands without shifting individual sources."""

import argparse
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from . import features as f

BANDS = ((1500, 3500), (3500, 8500), (8500, 16000))
SECTIONS = tuple(butter(4, bounds, fs=f.RATE, btype="bandpass", output="sos") for bounds in BANDS)


def timing(y, shift=0, additive=0):
    return float(
        f.db(f.power(y, shift, 5 + shift) + additive) - f.db(f.power(y, 5 + shift, 20 + shift) + additive)
    )


def response(x, scale=None):
    # Use the total signal as reference when ablating a path.
    normal = float(f.power(x, 30, 100)) if scale is None else scale
    band = [sosfilt(w, x, axis=0) for w in SECTIONS]
    high = band[1]
    cut = f.ramp(x)
    cut[: f.START] = 0
    return {
        "ref": normal,
        "full": [float(f.db(f.power(y, 0, 20)) - f.db(normal)) for y in band],
        "snr": [float(f.db(f.power(y, 0, 20)) - f.db(f.power(y, -100, -50))) for y in band],
        "first": float(f.db(f.power(high, 0, 5))),
        "T": timing(high),
        "shift": [timing(high, i) for i in (-2, 2)],
        "heardCut": timing(sosfilt(SECTIONS[1], cut, axis=0)),
        "floor": float(f.power(high, -100, -50) / normal),
    }


def case(row, x, selected):
    data = {n: response(x[n]) for n in ("real", "legacy", "raw")}
    for name in ("rail", "noise", "both"):
        part = x["rail"] + x["noise"] if name == "both" else x[name]
        data["omit_" + name] = response(x["raw"] - part, data["legacy"]["ref"])
    # Sensitivity to uncorrelated floor power. No background is rendered or presented.
    v = timing(
        sosfilt(SECTIONS[1], x["legacy"], axis=0), additive=data["real"]["floor"] * data["legacy"]["ref"]
    )
    levels = {n: float(f.db(f.power(sosfilt(SECTIONS[1], x[n], axis=0), 0, 5))) for n in f.v.BLOCKS}
    return {
        "id": f.v.g.key(row),
        "panel": row["id"] in selected,
        "flags": row["flags"],
        "music": data,
        "testFloor": v,
        "parts": levels,
    }


def run(root, out):
    selected = {r["id"] for r in f.v.g.selected()}
    rows = [case(r, x, selected) for r, x in f.bank(root)]
    data = {
        "study": "R54b-concentration",
        "scripts": [f.p.digest(s) for s in (__file__, f.__file__, f.v.__file__)],
        "bands": list(map(list, BANDS)),
        "input": f.CONTROL,
        "results": rows,
    }
    if not out.exists():
        f.p.write_new(out, data)
    f.require(data == f.h.read(out), "Changed timing")
    print(f.p.digest(out))
    for panel in (True, False):
        for dynamic in "PMF":
            z = [r["music"] for r in rows if r["panel"] == panel and r["id"][0] == dynamic]
            t = np.array([r["real"]["T"] - r["legacy"]["T"] for r in z])
            b = np.median([np.subtract(r["real"]["full"], r["legacy"]["full"]) for r in z], axis=0)
            print(panel, dynamic, len(z), np.median(t).round(2), int((t < 0).sum()), b.round(2))


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("root", type=Path)
    q.add_argument("out", type=Path)
    a = q.parse_args()
    run(a.root, a.out)
