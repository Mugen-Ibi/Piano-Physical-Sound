"""Post-line check for wider spectral structure. No fitted engine parameters."""
import json
import sys

import numpy as np
from scipy.stats import spearmanr

from .measure import HERE, db, digest, folder, frame, lines, obs, require, write
from .report import comb, med

EDGE = np.ceil(2000*2**(np.arange(-1, 14)/12)).astype(int)


def profile(signal, fs, row, tuning):
    i = round(row["t"]*fs)
    bg = round(.11*fs) if row["source"] == "maps" else i+round(2.1*fs)
    stack = np.array([lines.power(lines.spectrum(frame(signal, fs, j, 0, 180), fs))
                      for j in (i+round(fs*.02), i+round(fs*.22), bg)])
    freq = np.arange(EDGE[0], EDGE[-1])
    masks = comb(row["key"], tuning, True)
    if row["source"] == "b1":
        masks = np.r_[masks, 2882, 3362]
    safe = np.full(freq.shape, True)
    for f in masks:
        safe &= abs(freq-f) > 12
    raw = {}
    for mode, valid in (("all", np.ones_like(safe)), ("away", safe)):
        u, counts = [], []
        for a, b in zip(EDGE[:-1], EDGE[1:], strict=True):
            f = freq[valid & (freq >= a) & (freq < b)]
            counts.append(len(f))
            u.append(db(stack[:, f].mean(1)) if len(f) else np.zeros(3))
        p = np.array(u).T
        enough = np.array(counts)*3 >= np.diff(EDGE)
        contrast = p[:2]-p[2]
        difference = p[:2, 1:-1] - (p[:2, :-2]+p[:2, 2:])/2
        raw[mode] = []
        for j in (0, 1):
            raw[mode].append([dict(db=float(x), delta=float(min(contrast[j, k:k+3])))
                              if enough[k:k+3].all() else None for k, x in enumerate(difference[j])])
    return dict(source=row["source"], key=row["key"], dyn=row["dyn"], **raw)


def compare(group, mode, window, floor):
    bands = {}
    for label, a, b in (("low", 21, 44), ("mid", 45, 75), ("high", 76, 108)):
        profiles = [r[mode][window] for r in group if a <= r["key"] <= b]
        values = [[item["db"] for item in band if item and (not floor or item["delta"] >= 10)]
                  for band in zip(*profiles, strict=True)]
        bands[label] = dict(n=list(map(len, values)), db=[med(v) if len(v) >= 6 else None for v in values])
    valid = [j for j in range(12) if all(bands[b]["db"][j] is not None for b in ("low", "mid"))]
    x, y = [[bands[b]["db"][j] for j in valid] for b in ("low", "mid")]
    corr = float(spearmanr(x, y).statistic) if len(valid) >= 8 else None
    peaks = [j for j, u, v in zip(valid, x, y, strict=True) if min(u, v) >= 3]
    return dict(eligible=valid, peaks=peaks, rho=corr, bands=bands)


def run(dest):
    raw = dest/"rows.json"
    require(digest(raw) == json.loads((dest/"inputs.json").read_bytes())["rows"], "rows")
    records = {r["id"]: r for r in json.loads(raw.read_bytes()) if r["source"] == "maps"
               or (r["source"] == "b1" and r["dyn"] in (12, 56, 111))}
    tuning = {(r["source"], r["key"]): r["tuning"] for r in records.values() if "tuning" in r}
    profiles = []
    for item, path, _, _ in obs.items():
        if item["id"] in records:
            r = records.pop(item["id"])
            require(digest(path) == r["sha"], "metadata")
            fs, x = obs.fs.read(path, seconds=3)
            profiles.append(profile(x, fs, r, tuning[r["source"], r["key"]]))
    require(not records and len(profiles) == 354, "cohort")
    result = {}
    for v in ("P", "M", "F", 12, 56, 111):
        subset = [r for r in profiles if r["dyn"] == v]
        result[str(v)] = {mode+"_"+name: [compare(subset, mode, window, floor) for window in (0, 1)]
                          for mode in ("all", "away") for name, floor in (("raw", False), ("clear", True))}
    result.update(edges=EDGE.tolist(), rows=digest(raw), plan=digest(HERE/"broad.md"),
                  script=digest(__file__), report=digest(HERE/"report.py"))
    write(dest/"broad.json", result)
    print(digest(dest/"broad.json"))


if __name__ == "__main__":
    run(folder(sys.argv[1]))
