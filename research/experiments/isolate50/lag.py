"""R50e review. Recheck R50 correlations before rounding the lag selection."""

import numpy as np
from scipy.signal import resample_poly, sosfiltfilt

from research.experiments.low50 import probe as z
from research.experiments.strike48 import listen as l


def precise(low, first, second):
    a = z.clip(low, first)

    def pair(j):
        b = z.clip(low, second + j / 8)
        coefficient = float(np.sum(a * b) / np.sqrt(np.sum(a * a) * np.sum(b * b) + 1e-40))
        return coefficient, j / 8

    return max(map(pair, range(-160, 161)))


def compare():
    l.require(l.p.digest(z.ROOT / "done.json") == z.PIN, "Source")
    for row in l.sources(z.ROOT):
        if row["style"] != "RE" or not 54 <= row["keys"][0] <= 96:
            continue
        perf, wav, _ = l.h.performance(row)
        first, second = [off * 1000 for _, off, *_ in perf.notes[:2]]
        recorded = l.h.m.fs.read(wav, seconds=9)
        model = 48000, np.load(z.ROOT / (row["id"] + ".npy"), allow_pickle=False)
        for source, (fs, x) in zip(["real", "model"], [recorded, model], strict=True):
            low = sosfiltfilt(z.LOW, resample_poly(x.astype(float), 8000, fs, axis=0), axis=0)
            for offset in [0, -200]:
                times = first + offset, second + offset
                old = z.match(low, *times)
                fresh = precise(low, *times)
                l.require(old[0] == round(fresh[0], 3), "Rounded maximum changed")
                yield l.name(row), source, offset, old, fresh


if __name__ == "__main__":
    rows = list(compare())
    l.require(len(rows) == 68, "Coverage")
    for name, source, offset, old, fresh in rows:
        if source == "real" and offset == 0 and name in ("P_S0_M69", "P_S0_M54"):
            print(name, old, fresh)
    changes = [old[1] - fresh[1] for *_, old, fresh in rows]
    print(len(rows), np.count_nonzero(changes), max(map(abs, changes)))
