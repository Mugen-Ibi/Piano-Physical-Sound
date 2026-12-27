"""Post-scan persistence and control propagation diagnostics; see supplement.md."""
import json
import sys

import numpy as np

from .measure import A, BINS, HERE, R, TARGET, db, digest, folder, frame, lines, mech, obs, require, write
from .report import mark, med, scan

FREQ = np.r_[TARGET, 2882, 3362]


def long_peaks(p):
    k = FREQ-3 + np.argmax(p[FREQ[:, None]+np.arange(-3, 4)], axis=1)
    a, b, c = np.log(p[k-1]), np.log(p[k]), np.log(p[k+1])
    f = k + .5*(c-a)/(2*b-a-c)
    center = p[k[:, None]+np.arange(-1, 2)].sum(1)
    side = p[k[:, None]+np.r_[-10:-4, 5:11]].sum(1)/4
    prominence = (b>a) & (b>c) & (center > side * 10**.6)
    return f, db(center), prominence


def persistence(items):
    result = {}
    for dyn in (12, 23, 34, 45, 56, 67, 78, 89, 100, 111, "all"):
        matched = [data for velocity, data in items if dyn in (velocity, "all")]
        f, p, keep = np.array(matched).transpose(2, 1, 0, 3)
        both = keep.astype(bool).all(0) & (abs(f[0]-f[1]) <= .5)
        stable = both & (abs(p[0]-p[1]) <= 3)
        def summarize(j):
            good = both[:, j]
            return dict(both=int(good.sum()), stable=int(stable[:, j].sum()),
                        early=int(keep[0, :, j].sum()), late=int(keep[1, :, j].sum()),
                        df=med(abs(f[0, good, j]-f[1, good, j])),
                        earlyDB=med(p[0, :, j]), lateDB=med(p[1, :, j]),
                        decay=med(p[1, good, j]-p[0, good, j]), hz=med(f[0, good, j]))
        result[str(dyn)] = {str(f0): summarize(j) for j, f0 in enumerate(FREQ)}
    return result


def speed_check():
    data = mech.read(A/"control")
    raw = A/"detail/detail.bin"
    require(digest(raw) == json.loads((A/"detail/manifest.json").read_bytes())["detail"], "details")
    parts = np.memmap(raw, mode="r", dtype="<f4", shape=(88, 2, 7, mech.FRAMES, 2))
    diff, ratios, measured, predict = [], [], [], []
    for j in range(24):
        speed = data["speed"][j].astype(float)
        pred = speed**1.13
        c = np.array([lines.spectrum(frame(x, R, 0, 20, 200), R)[BINS]
                      for x in parts[j, :, 2].astype(float)])
        error = np.linalg.norm(c[1]-c[0]*pred[1]/pred[0])/np.linalg.norm(c[1])
        diff.append(error)
        ratios.append(db((abs(c[1])**2).sum()/(abs(c[0])**2).sum()) - 2*db(pred[1]/pred[0]))
        idx = np.arange(29, 32)
        position = np.sin((.09+.82*j/87)*np.pi*(idx+1)+.97*idx*idx)
        tail = np.interp(j, [0, 12, 24], [.00024, .00039, .000255])
        predict.append(2*db(abs(position)*tail*pred[:, None]))
        measured.append(db(lines.power(c).sum(2)))
    loss = np.array(measured)-np.array(predict)
    residual = abs(loss-np.median(loss, axis=0))
    return dict(max_relative=max(diff), max_db=max(map(abs, ratios)), spatial_max=residual.max(),
                spatial_median=med(residual.ravel()), spatial_range=np.ptp(measured, axis=0).tolist())


def secondary(group, s):
    tuning = {r["key"]: r["tuning"] for r in group if "tuning" in r}
    for row in group:
        mark(row, tuning[row["key"]])
    result = {}
    for mask in ("no_candidates", "fit_contrast", "fit_contrast_no_candidates"):
        def keep(a):
            outside = min(abs(a["hz"]-2882), abs(a["hz"]-3362)) > 12
            return (not mask.endswith("no_candidates") or outside) and (
                not mask.startswith("fit") or (a["fit"] > 12 and a["contrast"] is not None and a["contrast"] >= 10))
        part = [dict(r, lines=[a for a in r["lines"] if keep(a)]) for r in group]
        result[mask] = {name: scan(part, "phase", n, True)
                        for name, n in (("one", 1), ("repeat", 5 if s == "b1" else 2))}
    for d in ((12, 111) if s == "b1" else ("P", "F")):
        z = [r for r in group if r["dyn"] == d and r["key"] <= 44]
        result[str(d)] = dict(decay=med([r["target_sum"][1]-r["target_sum"][0] for r in z]),
                              decay2=med([r["target_sum"][2]-r["target_sum"][0] for r in z]))
    return result


def run(dest):
    raw = dest/"rows.json"
    require(digest(raw) == json.loads((dest/"inputs.json").read_bytes())["rows"], "identity")
    rows = json.loads(raw.read_bytes())
    b1 = {r["id"]: r for r in rows if r["source"] == "b1"}
    out = []
    for item, path, cue, events in obs.items():
        if item["set"] != "b1":
            continue
        r = b1.pop(item["id"])
        require(digest(path) == r["sha"] == item["expected"], "recording")
        rate, x = obs.fs.read(path, seconds=3)
        i = round(r["t"]*rate)
        spectra = [lines.power(lines.spectrum(frame(x, rate, i, a, a+1000), rate)) for a in (20, 1220)]
        out.append((r["dyn"], [long_peaks(p) for p in spectra]))
    require(not b1 and len(out) == 880, "missing")
    result = {s: secondary([r for r in rows if r["source"] == s], s) for s in ("maps", "b1")}
    result.update(velocity=speed_check(), long=persistence(out), rows=digest(raw),
                  plan=digest(HERE/"supplement.md"), script=digest(__file__), report=digest(HERE/"report.py"))
    write(dest/"explore.json", result)
    print(digest(dest/"explore.json"))


if __name__ == "__main__":
    run(folder(sys.argv[1]))
