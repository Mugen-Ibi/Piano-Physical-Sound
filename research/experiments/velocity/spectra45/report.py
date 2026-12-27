"""Paired errors and diagnostics from fixed R45b inputs."""
import json
import sys

import numpy as np
from scipy.stats import rankdata

from .measure import BANDS, WINDOWS, digest, output_folder, require, write

REGIONS = dict(all=(21, 108), low=(21, 44), mid=(45, 75), high=(76, 108), top=(88, 108))
BASE_METRICS = ("attack", "body", "relative")
SPECTRA = ("line", "outside", *(k+"_"+w for w in WINDOWS for k in BANDS))


def med(x):
    return float(np.median(x)) if len(x) else None


def pair_rows(rows, source):
    pairs = [(s, w) for s, w in zip(rows[::2], rows[1::2], strict=True)
             if s["set"] == source and s.get("ped") == w.get("ped")]
    require(all(s["v"] > w["v"] and s["set"] == w["set"] and s["key"] == w["key"] for s, w in pairs), "pairs")
    require(len(pairs) == len({s["key"] for s, _ in pairs}) == (88 if source == "b1" else 20), "pair count")
    return sorted(pairs, key=lambda p: p[0]["key"])


def error(data, corr=False):
    x = np.asarray(data, dtype=float).reshape(-1, 3)
    x = x[np.isfinite(x).all(1)]
    if not len(x):
        return dict(n=0)
    ref, base, alt = x.T
    delta = abs(alt-ref)-abs(base-ref)
    r = dict(n=len(x), real=med(ref), signed=med(alt-ref), absolute=med(abs(alt-ref)),
             movement=med(alt-base), abs_movement=med(abs(alt-base)), paired=med(delta),
             worse=int(sum(delta > 1e-8)), closer=int(sum(delta < -1e-8)),
             change=med(abs(alt-ref))-med(abs(base-ref)))
    if corr and len(x) >= 3 and np.ptp(ref) and np.ptp(alt):
        r["rho"] = float(np.corrcoef(rankdata(ref), rankdata(alt))[0, 1])
    return r


def sample(pair, path, metric, mode, span):
    def point(r):
        rec = r["values"][path]
        if mode == "main":
            return rec[metric]
        if mode == "raw":
            return rec["raw"][metric]
        if mode == "locked":
            z = rec[metric]
            return None if z is None else z + rec["ref"] - r["values"]["control"]["ref"] if path != "real" else z
        if mode == "tone":
            if r["timing"]["real"].get("tone") is None:
                return None
            mode2 = "tone" if path == "real" else "full"
        elif mode == "same":
            if r["timing"]["real"].get("tone") is None:
                return None
            mode2 = "full"
        else:
            mode2 = mode
        if mode2 == "persistent":
            return r["timing"][path][mode2]
        return r["timing"][path][mode2][metric]

    s, w = pair
    a = point(w)
    if not span:
        return a
    b = point(s)
    return None if a is None or b is None else b - a


def compare(pairs, name):
    out = {}
    paths = ("real", "control", name)

    def compute(metric, mode, span=False, subset=pairs, corr=False):
        return error([[sample(pair, p, metric, mode, span) for p in paths] for pair in subset], corr)

    for mode in ("main", "raw"):
        for metric in BASE_METRICS:
            out[mode+"_"+metric] = compute(metric, mode, True)
        out[mode+"_weak"] = compute("relative", mode)
    for metric in SPECTRA:
        out[metric] = compute(metric, "main", corr=True)
        if metric in ("line", "outside", "H_body"):
            out["locked_"+metric] = compute(metric, "locked")
    if name == "control":
        out["persistent"] = compute("line", "persistent")
        modes = ["full", "same", "tone"]
        if pairs[0][0]["set"] == "maps":
            modes.append("midi")
        for mode in modes:
            for metric in BASE_METRICS:
                out[mode+"_"+metric] = compute(metric, mode, True)
            out[mode+"_weak"] = compute("relative", mode)
        good = [p for p in pairs if all(r["background"] and r["background"][0] is not None
                                       and r["background"][0] >= 10 for r in p)]
        out["clear_attack"] = compute("attack", "main", True, good)
        good = [p for p in pairs if p[1]["background"] and p[1]["background"][1] is not None
                and p[1]["background"][1] >= 10]
        out["clear_high"] = compute("H_start", "main", False, good)
        for metric in BASE_METRICS:
            diffs = [sample(p, name, metric, "main", True)-sample(p, "real", metric, "main", True)
                     - sample(p, name, metric, "full", True)+sample(p, "real", metric, "full", True) for p in pairs]
            out["trim_"+metric] = dict(median=med(abs(np.array(diffs))), max=max(map(abs, diffs)))
    return out


def floors(rows):
    out = dict(n=len(rows))
    for field in ("background", "prior20", "prior5"):
        if field not in rows[0]:
            continue
        probes = [r[field] for r in rows if r[field] is not None]
        out[field] = dict(available=len(probes))
        for i, label in enumerate(("all", "high")):
            values = [p[i] for p in probes if p[i] is not None]
            out[field][label] = dict(finite=len(values), median=med(values),
                                     above=sum(x >= 10 for x in values), minimum=min(values, default=None))
    if all(r["key"] >= 76 for r in rows):
        for name in ("real", "control"):
            times = [r["timing"][name]["tone_ms"] for r in rows]
            valid = [x for x in times if x is not None]
            out[name] = dict(n=len(valid), median=med(valid), late=sum(x >= 20 for x in valid))
    return out


def report(rows):
    report = dict(reconstruction=max(r.get("reconstruction", 0.) for r in rows))
    for source in ("b1", "maps"):
        all_pairs = pair_rows(rows, source)
        result = report[source] = {}
        for region, (low, high) in REGIONS.items():
            pairs = [p for p in all_pairs if low <= p[0]["key"] <= high]
            if not pairs:
                continue
            paths = sorted(set(pairs[0][0]["values"]) - {"real"})
            result[region] = dict(keys=[w["key"] for _, w in pairs],
                                  weak=floors([w for _, w in pairs]), strong=floors([s for s, _ in pairs]),
                                  errors={name: compare(pairs, name) for name in paths})
        if source == "maps":
            result["all_P"] = floors([w for w in rows if w.get("dyn") == "P"])
    return report


def read(folder):
    inputs = json.loads((folder / "inputs.json").read_bytes())
    require(digest(folder / "rows.json") == inputs["rows"], "rows digest")
    return json.loads((folder / "rows.json").read_bytes())


if __name__ == "__main__":
    folder = output_folder(sys.argv[1])
    report_ = report(read(folder))
    report_.update(script=digest(__file__), inputs=digest(folder / "inputs.json"))
    write(folder / "summary.json", report_)
    print(digest(folder / "summary.json"))
