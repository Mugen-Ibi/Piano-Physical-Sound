"""Post-summary diagnostics, documented in followup.md."""
import sys
import numpy as np

from .measure import (HERE, R, BANDS, digest, frame, inputs, level, obs, output_folder, require,
                      spectrum, write)
from .report import error, med, pair_rows, read

MODES = [2111, 2457, 3041]


def sensitivity(pairs):
    pairs = [p for p in pairs if all(r["timing"]["real"].get("tone") for r in p)]
    def delta(pair, path, mode):
        def get(r):
            return (r["timing"]["real"][mode] if path == "real" else r["values"][path])["attack"]
        return get(pair[0]) - get(pair[1])
    return {mode: {name: error([[delta(p, a, mode) for a in ("real", "control", name)] for p in pairs])
                   for name in pairs[0][0]["values"] if name != "real"} for mode in ("full", "tone")}


def aligned(row, name, src, rate):
    i = round(rate*row["timing"][name]["fixed"])
    y = obs.common.highpass(rate, src[:i+round(rate*.22)])
    p = spectrum(frame(y, rate, i, 20, 200), rate)
    return p, y


def maps_floor(pairs, paths):
    details = {}
    for _, w in pairs:
        rate, src = obs.fs.read(paths[w["id"]], seconds=3)
        p, y = aligned(w, "real", src, rate)
        require(w["timing"]["real"]["fixed"] > .29, "overlap")
        b = spectrum(frame(y, rate, 0, 110, 290), rate)
        entry = details[w["key"]] = {}
        for name, (lo, hi) in BANDS.items():
            diff = w["values"]["control"][name+"_body"] - w["values"]["real"][name+"_body"]
            entry[name] = [level(p[lo:hi].sum() / b[lo:hi].sum()), diff]
    out = {}
    for label, region in (("all", (21, 108)), ("high", (76, 108)), ("low", (21, 44)), ("mid", (45, 75))):
        result = out[label] = {}
        for band in BANDS:
            x = np.array([d[band] for k, d in details.items() if region[0] <= k <= region[1]])
            clean = x[x[:, 0] >= 10]
            result[band] = dict(n=len(x), contrast=med(x[:, 0]), clear=len(clean),
                                signed=med(x[:, 1]), clear_signed=med(clean[:, 1]))
    return dict(rows=details, summary=out)


def occurrences(records, name, f):
    return sum(any(abs(v-f) <= 5 for v in w["timing"][name]["hz"]) for w in records)


def maximum(records, name):
    grid = {f for w in records for f in w["timing"][name]["hz"]}
    count = {f: occurrences(records, name, f) for f in sorted(grid)}
    best = max(count.values())
    return dict(hz=[f for f, n in count.items() if n == best], n=best)


def recurrence(records, data, stems, paths):
    peak = {n: maximum(records, n) for n in ("control", "real")}
    # A tie within a cluster is represented by the most frequent exact center, then lower Hz.
    def choose(name):
        centers = [f for w in records for f in w["timing"][name]["hz"]]
        return max(peak[name]["hz"], key=lambda f: (centers.count(f), -f))
    freqs = sorted(set(MODES + [choose("real"), choose("control")]))
    result = {f: {n: occurrences(records, n, f) for n in ("real", "control")} for f in freqs}
    details = {}
    for w in records:
        k = w["key"]
        j = k-21
        t = data[j, 0]["trace"].astype(float)
        rate, x = obs.fs.read(paths[w["id"]], seconds=3)
        inputs_ = {"real": x, "control": t[:, :2]*.70, "wire": t[:, 2:4]*.70,
                   "no_frame": (t[:, :2] - stems[j, 0, 2])*.70, "frame": stems[j, 0, 2].astype(float)*.70}
        p = {n: aligned(w, "real" if n == "real" else "control", signal, rate if n == "real" else R)[0]
             for n, signal in inputs_.items()}
        row = details[k] = {}
        for n in p:
            ref = p["real" if n == "real" else "control"][20:16000].sum()
            row[n] = {f: level(p[n][f-5:f+6].sum()/ref) for f in freqs}
        for n in ("real", "control"):
            lines = w["timing"][n]["hz"]
            def total(f):
                return p[n][f-5:f+6].sum()
            row[n+"_fraction"] = (sum(total(f) for f in lines if min(abs(f-m) for m in MODES) <= 5)
                                  / sum(map(total, lines))) if lines else None
    for f, summary in result.items():
        summary["levels"] = {n: med([d[n][f] for d in details.values()]) for n in inputs_}
        summary["delta"] = med([d["no_frame"][f] - d["control"][f] for d in details.values()])
    frac = {n: med([d[n+"_fraction"] for d in details.values() if d[n+"_fraction"] is not None])
            for n in ("real", "control")}
    return dict(peak=peak, frequency=result, mode_fraction=frac, rows=details)


def explore(folder):
    rows = read(folder)
    data, stems, _, groups, _ = inputs()
    paths = {r["id"]: p for pair in groups.values() for r, p, _ in pair}
    b1 = pair_rows(rows, "b1")
    result = dict(script=digest(__file__), plan=digest(HERE/"followup.md"), inputs=digest(folder/"inputs.json"),
                  maps=maps_floor(pair_rows(rows, "maps"), paths),
                  low=recurrence([w for _, w in b1 if w["key"] <= 44], data, stems, paths),
                  high=sensitivity([pair for pair in b1 if pair[0]["key"] >= 76]),
                  top=sensitivity([pair for pair in b1 if pair[0]["key"] >= 88]))
    write(folder / "explore.json", result)
    print(digest(folder / "explore.json"))


if __name__ == "__main__":
    explore(output_folder(sys.argv[1]))
