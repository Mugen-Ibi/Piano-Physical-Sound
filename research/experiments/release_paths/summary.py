"""Postprocessing of rows.jsonl from study.py, no recording traversal."""

import numpy as np
from study import axes
from models import json, sha256, variant, work, frozen
from collections import Counter


def med(v):
    return np.round(np.median(v, axis=0), 5).tolist()


def err(v):
    d = np.asarray(v)
    return [len(v), med(v), med(abs(d)), int((d > 0).sum())]


def rel(a, k="peak"):
    return a[k] - a["early"]


def group(g, k):
    result = {"n": len(g)}
    # For the full output, onset offsets are frozen before any intervention.
    result["observed"] = err([rel(a["output"], k) - rel(a["real"], k) for a in g])
    result["prelimit"] = err([rel(a["full"], k) - rel(a["real"], k) for a in g])
    if k == "early":
        del result["observed"], result["prelimit"]
    clear = [a for a in g if k != "early" and a["real"][k] >= a["real"]["bg"] + 10]
    if clear:
        result["clear"] = err([rel(a["output"], k) - rel(a["real"], k) for a in clear])
    selected = [a for a in g if a["paths"]["strings"]["at"][k] is not None]
    result["valid"] = len(selected)
    if not selected:
        return result
    for axis, names in axes.items():
        data = np.array([[a["paths"][n]["at"][k] for n in names] for a in selected])
        winners = data[:, :, 0].argmax(1)
        result[axis] = dict(
            median=med(data),
            wins=np.bincount(winners, minlength=len(names)).tolist(),
            negative=(data[:, :, 0] < -0.01).sum(0).tolist(),
            closure=float(abs(data[:, :, 0].sum(1) - 1).max()),
        )
        if k in ("peak", "raw"):
            fixed = []
            new = []
            for a in selected:
                missing = [a["paths"][n]["without"] for n in names]
                fixed.append([abs(t[k] - a["full"]["early"] - rel(a["real"], k)) for t in missing])
                new.append([abs(rel(t, k) - rel(a["real"], k)) for t in missing])
            result[axis].update(fixed=med(fixed), new=med(new))
    return result


def paired(pairs, key="peak", realKey=None):
    if not pairs:
        return {}

    def terms(a, k):
        return np.array([a["early"], a[k], rel(a, k)])

    ref = np.array([terms(p["real"], realKey or key) - terms(f["real"], realKey or key) for p, f in pairs])
    result = dict(n=len(pairs), real=med(ref))
    for name in ["output", "full", *axes["origin"], *axes["transfer"]]:

        def value(a):
            z = a[name] if name in ("output", "full") else a["paths"][name]["without"]
            return terms(z, key)

        model = np.array([value(p) - value(f) for p, f in pairs])
        result[name] = [med(model), med(abs(model - ref))]
    return result


def collect(rows):
    assert Counter(a["style"] for a in rows) == dict(NO=90, ST=90, RE=28)
    assert len({a["id"] for a in rows}) == 208
    out = dict(
        axes=axes,
        hashes={k: sha256("".join(a[k] for a in rows).encode()).hexdigest() for k in ["base", "mid", "wav"]},
        bounds={axis: np.max([a["bounds"][axis] for a in rows], axis=0).tolist() for axis in axes},
        limiter=np.max([a["limit"] for a in rows], axis=0).tolist(),
        relimit=max(a["relimit"] for a in rows),
        frozen=frozen(),
        probes={k: variant.identity(work / k) for k in ("baseline", "probe")},
    )
    for style in ("NO", "ST", "RE"):
        cases = [a for a in rows if a["style"] == style]
        high = [a for a in cases if a["key"] >= 72]
        dry = [a for a in cases if a["key"] < 89 and not a["ped"]]
        groups = {
            "high": high,
            "low": [a for a in cases if a["key"] < 72],
            "72-88": [a for a in high if a["key"] < 89],
            "89+": [a for a in high if a["key"] >= 89],
            "dry": [a for a in high if not a["ped"]],
            "wet": [a for a in high if a["ped"]],
            **{k: [a for a in high if a["dyn"] == k] for k in "PMF"},
        }
        b = out[style] = {k: group(g, "peak") for k, g in groups.items() if g}
        b["early"] = group(high, "early")
        b["tailDry"] = group(dry, "tail")
        if style == "RE":
            b["gapDry"] = group(dry, "gap")
        if style == "NO":
            b["raw"] = group(high, "raw")
            pairs = [
                (a, f)
                for a in high
                for f in high
                if a["dyn"] == "P" and f["dyn"] == "F" and a["key"] == f["key"] and a["ped"] == f["ped"]
            ]
            assert len(pairs) == 10
            b["PF"] = {
                k: paired(pairs, "raw" if k == "raw" else "peak", k) for k in ("peak", "raw", "minus", "plus")
            }
            b["shift"] = {
                k: err([rel(a["output"]) - rel(a["real"], k) for a in high])
                for k in ["minus", "peak", "plus"]
            }

            def error(a, k):
                return rel(a["output"], k) - rel(a["real"], k)

            b["signChange"] = [a["id"] for a in high if error(a, "peak") * error(a, "raw") < 0]

        def discrepancy(a):
            return rel(a["output"]) - rel(a["real"])

        def show(a):
            return [a["id"], discrepancy(a), [a["paths"][n]["at"]["peak"] for n in axes["origin"]]]

        b["extremes"] = [show(fn(high, key=discrepancy)) for fn in [min, max]]
        valid = [a for a in high if a["paths"]["strings"]["at"]["peak"] is not None]
        b["opposed"] = show(
            min(valid, key=lambda a: min(a["paths"][n]["at"]["peak"][0] for n in axes["origin"]))
        )
    return out


if __name__ == "__main__":
    assert frozen() == json.loads((work / "freeze.json").read_bytes())
    rows = [json.loads(line) for line in (work / "rows.jsonl").read_text().splitlines()]
    (work / "summary.json").write_text(json.dumps(collect(rows), allow_nan=False, separators=(",", ":")))
