import json
from hashlib import sha256
from model import work, modes, here, v
import numpy as np
import field_study as fs

names = ["real", *modes]
metrics = ["level", "bright", "center", "attack", "late", "crest"]


def med(a):
    return np.round(np.median(a, axis=0), 4).tolist()


def point(row, mode):
    z = row[mode]
    return np.array([z[k] for k in metrics])


def pressure(z):
    return [20 * np.log10(z["speed"]), 20 * np.log10(z["hard"]), 20 * np.log10(z["impulse"]), z["duration"]]


def stage(h, l):
    pairs = list(zip(h, l))
    if not pairs:
        return {}
    assert all(a["key"] == b["key"] and a["v"] > b["v"] for a, b in pairs)
    change = np.array([[point(a, k) - point(b, k) for k in names] for a, b in pairs])
    error = change[:, 1:] - change[:, 0:1]
    better = abs(error) < abs(error[:, 0:1])

    def erb(row):
        return np.array([row[k]["erb"] for k in names])

    def mae(x):
        return abs(x[:, 1:] - x[:, 0:1]).mean(2)

    upper = np.array([erb(a) for a, b in pairs])
    lower = np.array([erb(b) for a, b in pairs])
    out = dict(
        n=len(pairs),
        velocity=med([[a["v"], b["v"], a["v"] - b["v"]] for a, b in pairs]),
        delta=med(change),
        error=med(error),
        absolute=med(abs(error)),
        both=better[:, :, :2].all(2).sum(0).tolist(),
        erb=med(mae(upper - lower)),
        highErb=med(mae(upper)),
        lowErb=med(mae(lower)),
        motion=med(np.array([[np.subtract(pressure(a[k]), pressure(b[k])) for k in modes[:4]] for a, b in pairs])),
        timing=med([[z["A"]["own"] - z["G"]["own"] for z in (a, b)] for a, b in pairs]),
    )

    def alternate(a):
        return np.array([a["B"][k] - a["real"][k] for k in ("alt", "altBright")])

    out["alt"] = med(abs(np.array([alternate(a) - alternate(b) for a, b in pairs])))
    out["extreme"] = []
    for i in (0, 1):
        ix = abs(error[:, 0, i]).argmax()
        a, b = pairs[ix]
        out["extreme"].append([a["key"], a["v"], b["v"], round(error[ix, 0, i], 3)])
    # Sensitivity: add each recording's background at the measured
    # background/reference ratio to a unit-power synthetic spectrum.
    noise = []
    clean = []
    cleanHi = []

    def add(z):
        r = z["real"]
        x = 10 ** ((r["bg"] - r["level"]) / 10)
        y = 10 ** ((r["bgHi"] - r["level"]) / 10)
        return np.array([fs.db(1 + x), fs.db(10 ** (z["B"]["bright"] / 10) + y) - fs.db(1 + x) - z["B"]["bright"]])

    for i, (a, b) in enumerate(pairs):
        if any(z["real"]["bg"] is None for z in [a, b]):
            continue
        d = error[i, 0, :2]
        noise.append([*abs(d), *abs(d + add(a) - add(b))])
        if all(z["real"]["level"] - z["real"]["bg"] >= 20 for z in (a, b)):
            clean.append(abs(d))
        if all(z["real"]["level"] + z["real"]["bright"] - z["real"]["bgHi"] >= 20 for z in (a, b)):
            cleanHi.append(abs(d))
    for key, vv in zip(("noise", "clean", "cleanHi"), (noise, clean, cleanHi)):
        if vv:
            out[key] = [len(vv), med(vv)]
    return out


def summarize(rows):
    out = dict(
        metrics=metrics,
        modes=modes,
        identity=v.identity(work / "probe"),
        frozen={p.name: fs.sha(p) for p in [here / "plan.md", here / "study.py", here / "model.py",
                                           here / "observations.py"]},
    )
    for dataset in ("maps", "b1"):
        g = [a for a in rows if a["set"] == dataset]
        assert len(g) == len(set(a["id"] for a in g)) == (90 if dataset == "maps" else 880)
        b = out[dataset] = dict(
            hash=sha256("".join(a["sha"] + a.get("mid", "") for a in g).encode()).hexdigest(),
            bg=sum(a["real"]["bg"] is not None for a in g),
            maxpeak=max(a["real"]["peak"] for a in g),
            clipped=sum(a["real"]["peak"] >= 0.999 for a in g),
            limiter=max(abs(a["B"]["level"] - a["L"]["level"]) for a in g),
        )
        by = {(a["key"], a.get("ped"), a.get("dyn", a["v"])): a for a in g}
        assert len(by) == len(g)
        for lo, hi in [("P", "F")] if dataset == "maps" else [(12, 111), (12, 56), (56, 111)]:
            pairs = [(a, by[k, p, lo]) for (k, p, d), a in by.items() if d == hi and (k, p, lo) in by]
            sections = b[str(lo) + "-" + str(hi)] = {}
            for label, i, j in [("all", 21, 108), ("bass", 21, 44), ("mid", 45, 75), ("high", 76, 108)]:
                part = [(a, c) for a, c in pairs if i <= a["key"] <= j]
                if part:
                    sections[label] = stage(*zip(*part))
            if dataset == "maps":
                for p in [0, 1]:
                    sections["ped" + str(p)] = stage(*zip(*[(a, c) for a, c in pairs if a["ped"] == p]))
    return out


if __name__ == "__main__":
    rows = [json.loads(x) for x in (work / "rows.jsonl").read_text().splitlines()]
    (work / "summary.json").write_text(json.dumps(summarize(rows), allow_nan=False, separators=(",", ":")))
