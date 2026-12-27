"""Reconstruct the effects from stored trials and contrast within each piano and register."""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import compare, contrasts
from . import measure as m

NAMES = m.NAMES
FIELDS = (
    "body",
    "bright",
    "attack",
    "h2",
    "high",
    "concentration",
    "h2_late",
    "h2_end",
    "late",
    "all_late",
    "all_end",
    "crest",
)
require = m.require
med = np.median


def take(rows, name, window):
    return [r["real"] if name == "real" else r[name][window] for r in rows]


def values(items):
    x = np.array([[r[k] for k in FIELDS] for r in items])
    require(x.shape == (len(items), len(FIELDS)) and np.isfinite(x).all(), "Invalid range")
    return x


def hits(items):
    return sum(int(b) for r in items for b in r["targets"])


def endpoints(items):
    stereo = [s["stereo"] for s in items if s["stereo"] is not None]
    wire = [s["moving_drop"] for s in items if s.get("moving_drop") is not None]
    return {
        "targets": hits(items),
        "med": med(values(items), axis=0).tolist(),
        "stereo_n": len(stereo),
        "stereo": float(med(stereo)) if stereo else None,
        "moving_n": len(wire),
        "moving_drop": float(med(wire)) if wire else None,
        "moving_hits": sum(r["moving_hits"] for r in items),
        "moving_expected": sum(r["wire_count"] for r in items),
    }


def change(a, b):
    return {
        "median": med(a, axis=0).tolist(),
        "delta": (med(a, axis=0) - med(b, axis=0)).tolist(),
        "paired_delta": med(a - b, axis=0).tolist(),
        "closer": (a < b).sum(axis=0).tolist(),
        "farther": (a > b).sum(axis=0).tolist(),
    }


def group(pairs, window):
    require(bool(pairs), "No matched endpoints")
    strong, weak = zip(*pairs, strict=True)
    result = {"n": len(pairs), "keys": [h["key"] for h in strong]}
    for name in ("real", *NAMES):
        low, high = (take(rows, name, window) for rows in (weak, strong))
        a, b = values(low), values(high)
        result[name] = {"weak": endpoints(low), "strong": endpoints(high)}
        if name == "real":
            ref = b - a
            continue
        residual = b - a - ref
        if name == "control":
            base = abs(residual)
        result[name].update(signed=med(residual, axis=0).tolist(), error=change(abs(residual), base))
    return result


def margin(rows, window):
    usable = [r for r in rows if r["real"]["margin"] >= 10]
    out = {"all": len(rows), "n": len(usable)}
    if usable:
        ref = values(take(usable, "real", window))
        for name in NAMES:
            x = values(take(usable, name, window))
            # No attempt to compare raw level without a calibration.
            out[name] = {
                k: float(med(abs(x[:, j] - ref[:, j])))
                for j, k in enumerate(FIELDS)
                if k not in ("body", "attack")
            }
    return out


def compare_source(rows, source, window, original):
    selected = [r for r in rows if r["set"] == source]
    lo, hi = compare.ENDPOINTS[source][0]
    pairs = contrasts.pairs(selected, lo, hi)
    require(len(pairs) == (88 if source == "b1" else 20), "Wrong cohort")
    spans = {}
    for band, (a, b) in compare.BANDS.items():
        subset = [(h, l) for h, l in pairs if a <= h["key"] <= b]
        data = group(subset, window)
        prior = original[source]["spans"][f"{lo}-{hi}"][band]["absolute"][0]
        np.testing.assert_allclose(data["control"]["error"]["median"][:3], prior, rtol=0, atol=1.0e-9)
        data["margin_pairs"] = sum(min(h["real"]["margin"], l["real"]["margin"]) >= 10 for h, l in subset)
        spans[band] = data
    velocities = defaultdict(list)
    for r in selected:
        velocities[str(r.get("dyn", r["v"]))].append(r)
    clean = {}
    for v, items in velocities.items():
        clean[v] = {
            band: margin([r for r in items if a <= r["key"] <= b], window)
            for band, (a, b) in compare.BANDS.items()
        }
    return {"spans": spans, "margin": clean}


def flags(results, peaks):
    out = {}
    for name in NAMES:
        reasons = []
        target = {}
        for window, sources in results.items():
            bass = sources["b1"]["spans"]["bass"]
            x = bass["control"]["weak"]
            require(x["targets"] == 70, "R45c low-register count changed")
            item = bass[name]["weak"]
            j = FIELDS.index("concentration")
            delta = item["med"][j] - x["med"][j]
            target[window] = {
                "detected": item["targets"],
                "concentration_change": delta,
                "response": 2 * item["targets"] <= x["targets"] and delta <= -3,
            }
            for source, series in sources.items():
                for band, cell in series["spans"].items():
                    for k, d in zip(FIELDS[:5], cell[name]["error"]["delta"][:5], strict=True):
                        limit = 0.1 if band == "all" and k in ("body", "bright") else 0.5
                        if d > limit:
                            reasons.append([window, source, band, k, d, limit])
        out[name] = {
            "target": target,
            "span_holds": reasons,
            "peak_gt_one": peaks[name]["over"],
            "diagnostic": name in ("control", "equal", "mute"),
        }
    return out


def summarize(root):
    rows, start, finish = m.replay(root)
    old = m.historical.read(m.historical.ORIGINAL)["effects"]
    results = {
        clock: {src: compare_source(rows, src, clock, old) for src in ("b1", "maps")}
        for clock in ("common", "own")
    }
    peak = {}
    for n in NAMES:
        shifts = [1000 * (r[n]["own"]["time"] - r[n]["common"]["time"]) for r in rows]
        peak[n] = {
            "changed": sum(r[n]["pcm"] != r["control"]["pcm"] for r in rows),
            "max": max(r[n]["peak"] for r in rows),
            "over": sum(r[n]["peak"] > 1 for r in rows),
            "shifts": sum(z != 0 for z in shifts),
            "shift_ms": [min(shifts), max(shifts)],
            "pcm": canonical([r[n]["pcm"] for r in rows]),
        }
    return {
        "id": m.models.ID,
        "scope": "dev",
        "start": start,
        "finish": finish,
        "analysis": ledger.digest(__file__),
        "contrast": ledger.digest(contrasts.__file__),
        "identical_lr": [r["id"] for r in rows if r["real"]["identical_lr"]],
        "fields_db": list(FIELDS),
        "order": list(NAMES),
        "peak": peak,
        "results": results,
        "diagnostics": flags(results, peak),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = summarize(args.root)
    path = args.root / "summary.json"
    if args.verify:
        require(m.historical.read(path) == result, "Different report")
    else:
        ledger.write_new(path, result)
    for name, item in result["diagnostics"].items():
        print(name, item["target"]["common"], len(item["span_holds"]))
    print(ledger.digest(path))
