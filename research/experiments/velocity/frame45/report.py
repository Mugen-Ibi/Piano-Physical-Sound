"""R45c per-key recurrence, frequency masks, reference shifts and frame diagnostics."""
from collections import Counter
import json
import sys

import numpy as np

from .measure import TARGET, db, digest, folder, require, write


def med(seq):
    return float(np.median(seq)) if len(seq) else None


def near(f, center):
    return abs(f-center) <= 3


def comb(key, t, fitted):
    b, f = (t["B"], t["f1"]) if fitted else (0., 440*2**((key-69)/12))
    n = np.arange(1, int(4300/f)+2)
    return n*f*np.sqrt((1+b*n*n)/(1+b))


def mark(row, tuning):
    eq, fit = [comb(row["key"], tuning, fitted) for fitted in (False, True)]
    for line in row["lines"]:
        line.update(eq=float(min(abs(eq-line["hz"]))), fit=float(min(abs(fit-line["hz"]))))


def select(line, mode):
    if mode == "any":
        return True
    if abs(line["phase"]) > 60:
        return False
    if mode.startswith("eq"):
        return line["eq"] > int(mode[2:])
    if mode in ("fit6", "fit12"):
        return line["fit"] > int(mode[3:])
    if mode in ("tri", "strict") and not line["tri"]:
        return False
    if mode in ("contrast", "strict") and (line["contrast"] is None or line["contrast"] < 10):
        return False
    return mode != "strict" or line["fit"] > 12


def random_max(votes):
    """Rotate the observed key votes, preserving multi-dynamic repetitions and local clustering."""
    rng = np.random.default_rng(4503)
    keys, f = np.nonzero(votes)
    sims = []
    for start in range(0, 999, 37):
        shift = rng.integers(0, 250, size=(37, len(votes)))
        idx = ((f+shift[:, keys]) % 250) + (f//250)*250 + np.arange(37)[:, None]*2000
        sim = np.bincount(idx.ravel(), minlength=37*2000).reshape(37, 2000)
        sims.extend(sim.max(1).tolist())
    return dict(n=len(sims), q=np.quantile(sims, [.5, .95, .99, 1], method="higher").tolist(),
                ge=int(sum(v >= votes.sum(0).max() for v in sims)))


def scan(rows, mode, threshold, permute=False):
    mat = np.zeros((88, 2000), dtype=int)
    hits = []
    for r in rows:
        for line in r["lines"]:
            if select(line, mode):
                j = line["hz"]-2000
                mat[r["key"]-21, max(0, j-3):j+4] += 1
                hits.append((r, line))
    votes = mat >= threshold
    scores = votes.sum(0)
    def at(hz):
        matches = [(r, line) for r, line in hits if near(line["hz"], hz) and votes[r["key"]-21, hz-2000]]
        def per_key(fn):
            return med([med([fn(a) for r, a in matches if r["key"] == k]) for k in keys])
        keys = sorted({r["key"] for r, a in matches})
        require(len(keys) == scores[hz-2000], "vote mismatch")
        return dict(hz=hz, keys=keys, n=len(keys), hits=len(matches), ref=per_key(lambda a: a["ref"]),
                    band=per_key(lambda a: a["band"]), drop=per_key(lambda a: a["drop"]),
                    harmonic=sum(a["fit"] <= 12 for _, a in matches),
                    above=sum(a["contrast"] is not None and a["contrast"] >= 10 for _, a in matches),
                    tri=sum(a["tri"] for _, a in matches))
    peaks = []
    work = scores.copy()
    for _ in range(4):
        j = int(work.argmax())
        if not work[j]:
            break
        peaks.append(at(j+2000))
        work[max(0, j-8):j+9] = 0
    return dict(top=peaks, maximum=int(scores.max()), fixed=[at(int(f)) for f in TARGET],
                any_key=int(np.any(votes, axis=1).sum()), lines=len(hits),
                shifts=random_max(votes) if permute else None)


def strike_stats(rows):
    result = dict(n=len(rows), band=med([r["band"][0] for r in rows]),
                  targets=med([r["target_sum"][0] for r in rows]),
                  frac=med([r["target_sum"][0]-r["band"][0] for r in rows]))
    if rows[0]["background"] is not None:
        background = [r["band"][0]-r["background"] for r in rows]
        result.update(background=med(background), clear=sum(d >= 10 for d in background))
    for mode in ("any", "phase", "tri", "fit12", "contrast", "strict"):
        group = [[a for a in r["lines"] if select(a, mode)] for r in rows]
        lines = [a for g in group for a in g]
        result[mode] = dict(n=sum(bool(g) for g in group), lines=len(lines),
            fixed=[sum(any(near(a["hz"], f) for a in g) for g in group) for f in TARGET.tolist()],
            anyfixed=sum(any(any(near(a["hz"], f) for f in TARGET) for a in g) for g in group),
            eq6=sum(a["eq"] <= 6 for a in lines), fit6=sum(a["fit"] <= 6 for a in lines),
            fit12=sum(a["fit"] <= 12 for a in lines),
            share=med([sum(10**(a["band"]/10) for a in g) for g in group]))
    if rows[0]["source"] == "control":
        result["path"] = {name: {metric: med([r["path"][name][metric] for r in rows])
                                  for metric in ("sum", "band")} for name in ("frame", "muted", "fit", "full")}
        for metric in ("sum", "band"):
            result["path"]["delta_"+metric] = med([r["path"]["muted"][metric]-r["path"]["full"][metric]
                                                    for r in rows])
    return result


def paired(rows, w, s, source):
    weak, strong = [{r["key"]: r for r in rows if r["dyn"] == j} for j in (w, s)]
    require(weak.keys() == strong.keys(), "endpoints")
    pairs = [(r, strong[k]) for k, r in weak.items() if r["ped"] == strong[k]["ped"]]
    out = dict(n=len(pairs))
    if pairs:
        out["delta"] = {m: med([b[m][0]-a[m][0] for a, b in pairs]) for m in ("band", "target_sum")}
        if source == "control":
            diff = [b["path"]["frame"]["sum"]-a["path"]["frame"]["sum"] + b["ref"]-a["ref"]
                    -2*1.13*db(b["speed"]/a["speed"]) for a, b in pairs]
            out["speed_error"] = max(map(abs, diff))
    return out


def summarize(rows, source):
    w, s, count = ("P", "F", 2) if source == "maps" else (12, 111, 5 if source == "b1" else 2)
    tuning = {r["key"]: r["tuning"] for r in rows if r["dyn"] == s}
    require(len(tuning) == (30 if source == "maps" else 88), "strong samples")
    for r in rows:
        mark(r, tuning[r["key"]])
    result = dict(methods=dict(Counter(t["method"] for t in tuning.values())), groups={}, scan={})
    for label, a, b in (("all", 21, 108), ("low", 21, 44), ("mid", 45, 75), ("high", 76, 108)):
        g = [r for r in rows if a <= r["key"] <= b]
        group = dict(paired=paired(g, w, s, source), strikes={})
        for dyn in sorted({r["dyn"] for r in g}):
            group["strikes"][str(dyn)] = strike_stats([r for r in g if r["dyn"] == dyn])
        if source == "maps":
            eligible = {r["key"] for r in g if r["dyn"] == w and
                        any(z["dyn"] == s and z["key"] == r["key"] and z["ped"] == r["ped"] for z in g)}
            if eligible:
                group["same"] = {d: strike_stats([r for r in g if r["dyn"] == d and r["key"] in eligible])
                                 for d in (w, s)}
        result["groups"][label] = group
    for mode in ("any", "phase", "tri", "eq6", "eq12", "fit6", "fit12", "contrast", "strict"):
        if source == "control" and mode in ("contrast", "strict"):
            continue
        result["scan"][mode] = {name: scan(rows, mode, n, mode in ("phase", "fit12", "strict"))
                                for name, n in (("one", 1), ("repeat", count))}
    return result


def injected(rows):
    out = {}
    for v in (12, 111):
        trials = [r for r in rows if r["key"] <= 44 and r["dyn"] == v]
        controls = [r for r in trials if r["source"] == "control"]
        actual = {r["key"]: r for r in trials if r["source"] == "b1"}
        cases, gain = [], {}
        for r in controls:
            for f in TARGET:
                if any(near(a["hz"], f) and select(a, "phase") for a in r["lines"]):
                    prior = any(near(a["hz"], f) and select(a, "phase") for a in actual[r["key"]]["lines"])
                    cases.append((r, f, prior))
        for step in ("0", "10", "20"):
            gain[step] = sum(not prior and any(near(hz, f) for hz in r["injected"][step]) for r, f, prior in cases)
        out[str(v)] = dict(control=len(cases), original=sum(prior for r, f, prior in cases), gained=gain,
                           fit_error=max(abs(r["path"]["frame"]["sum"]-r["path"]["fit"]["sum"]) for r in controls))
    return out


def run(dest):
    raw = dest/"rows.json"
    require(digest(raw) == json.loads((dest/"inputs.json").read_bytes())["rows"], "identity")
    rows = json.loads(raw.read_bytes())
    result = {s: summarize([r for r in rows if r["source"] == s], s) for s in ("control", "maps", "b1")}
    result.update(injection=injected(rows), rows=digest(raw), script=digest(__file__))
    write(dest/"summary.json", result)
    print(digest(dest/"summary.json"))


if __name__ == "__main__":
    run(folder(sys.argv[1]))
