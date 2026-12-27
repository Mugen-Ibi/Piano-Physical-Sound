"""Common development summaries for instruments measured by velocity.compare."""
from itertools import pairwise

import numpy as np

from .compare import BANDS, ENDPOINTS, FIELDS, require


def med(x):
    return np.median(np.asarray(x), axis=0).round(6).tolist()


def pairs(rows, lo, hi):
    index = {(r["key"], r.get("ped"), r.get("dyn", r["v"])): r for r in rows}
    require(len(index) == len(rows), "Duplicate recording")
    result = []
    for (key, ped, vel), row in sorted(index.items()):
        if vel == hi and (key, ped, lo) in index:
            lower = index[key, ped, lo]
            require(row["v"] > lower["v"], "Velocity labels reversed")
            result.append((row, lower))
    return result


def detail(group, names, *, brief=False):
    if not group:
        return None
    models = ["real", *names]
    if brief:
        models += ["S", "K"]
    def value(r, k):
        x = r[k]
        return x["short"] if brief and k in names else x

    def table(r, fields):
        return np.asarray([[value(r, k)[i] for i in fields] for k in models])

    def difference(field):
        return np.asarray([table(a, field) - table(b, field) for a, b in group])
    delta = difference(FIELDS)
    signed = delta[:, 1:] - delta[:, :1]
    errors = np.abs(signed)
    does = errors[:, :, :2] < errors[:, :1, :2]
    worse = errors[:, :, :2] > errors[:, :1, :2]
    erb = np.asarray([[[value(r, k)["erb"] for k in models] for r in pair] for pair in group])
    require(erb.shape == (len(group), 2, len(models), 40), "Unexpected spectral bands")
    diff = erb[:, 0] - erb[:, 1]
    out = dict(n=len(group), velocity=med([[a["v"], b["v"], a["v"]-b["v"]] for a, b in group]),
               signed=med(signed), absolute=med(errors), delta=med(delta),
               both=does.all(axis=2).sum(axis=0).tolist(), both_worse=worse.all(axis=2).sum(axis=0).tolist(),
               erb=med(abs(diff[:, 1:] - diff[:, :1]).mean(axis=-1)),
               endpoints_erb=med(abs(erb[:, :, 1:] - erb[:, :, :1]).mean(axis=-1)))
    if not brief:
        # Apply the development limit to unrounded medians.
        m = np.median(errors[:, :, :2], axis=0)
        out["above_limit"] = (m - m[:1] > .1).any(axis=1).tolist()
        change = difference(("alt", "altBright"))
        out["sensitivity"] = med(abs(change[:, 1:] - change[:, :1]))
        out["worst"] = []
        for m in range(len(names)):
            points = []
            for j in range(2):
                i = int(errors[:, m, j].argmax())
                a, b = group[i]
                points.append([a["key"], a.get("ped"), a["v"], b["v"], round(signed[i, m, j].item(), 6)])
            out["worst"].append(points)
    return out


def level_steps(rows, names):
    levels = sorted({r["v"] for r in rows})
    require(levels == list(range(12, 112, 11)), "Wrong grand velocities")
    result = {}
    for band, (lo, hi) in BANDS.items():
        keys = [r for r in rows if lo <= r["key"] <= hi]
        observations = [pairs(keys, a, b) for a, b in pairwise(levels)]
        require(all(len(g) == hi-lo+1 for g in observations), "Incomplete layer")
        steps = np.array([[[a[k]["level"]-b[k]["level"] for k in ("real", *names)]
                           for a, b in layer] for layer in observations])
        result[band] = dict(n=(hi-lo+1)*9, reversals=(steps < 0).sum(axis=(0, 1)).tolist(),
                            worst=steps.min(axis=(0, 1)).round(5).tolist(),
                            consecutive=med(steps.transpose(1, 0, 2)), by_pair=(steps < 0).sum(axis=1).tolist())
    return result


def summarize(rows, names):
    require(names[0] == "control" and len(set(names)) == len(names), "Control must be first")
    result = dict(fields=FIELDS, instruments=names, brief_extra=["S", "K"])
    for key, wanted in (("maps", 90), ("b1", 880)):
        g = [r for r in rows if r["set"] == key]
        require(len(g) == wanted, "Unexpected source")
        cohort = result[key] = dict(n=wanted, peak=[max(r[m]["peak"] for r in g) for m in ("real", *names)],
                                    over=[sum(r[m]["peak"] >= .999 for r in g) for m in ("real", *names)])
        for lo, hi in ENDPOINTS[key]:
            section = cohort[f"{lo}-{hi}"] = {}
            selected = pairs(g, lo, hi)
            require(len(selected) == (20 if key == "maps" else 88), "Different number of spans")
            subs = {band: [(a, b) for a, b in selected if i <= a["key"] <= j] for band, (i, j) in BANDS.items()}
            if key == "maps":
                subs.update({f"ped{p}": [(a, b) for a, b in selected if a["ped"] == p] for p in (0, 1)})
            for label, subset in subs.items():
                section[label] = detail(subset, names)
                if label not in ("ped0", "ped1"):
                    section[label]["short"] = detail(subset, names, brief=True)
            if (lo, hi) in (("P", "F"), (12, 111)):
                cohort["holds"] = section["all"]["above_limit"]
        if key == "b1":
            cohort["steps"] = level_steps(g, names)
            for name in names[1:]:
                q = cohort.setdefault("late_motion", {})
                valid = [r for r in g if all(r[m]["pitch"] is not None for m in ("control", name))]
                require(valid, "No matched spectral maxima")
                pitch = np.array([r[name]["pitch"]-r["control"]["pitch"] for r in valid])
                tail = np.array([r[name]["tail"]-r["control"]["tail"] for r in g])
                q[name] = dict(pitches=len(valid), tails=len(tail),
                               pitch=med(pitch), pitch_abs=med(abs(pitch)), pitch_max=float(abs(pitch).max()),
                               tail=med(tail), tail_abs=med(abs(tail)), tail_max=float(abs(tail).max()))
    return result
