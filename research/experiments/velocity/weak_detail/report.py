"""R44c. A paired error comparison at a fixed population, with explicit nondetection counts."""

import argparse
from pathlib import Path

import numpy as np

from .. import compare, contrasts
from . import features, measure
from .measure import NAMES, ledger, read, require

SOURCES = ("real", *NAMES)
BANDS = compare.BANDS
LEVELS = {"b1": (12, 23, 34, 56, 111), "maps": ("P", "M", "F")}


def med(x):
    return np.median(x, axis=0).round(8).tolist()


def errors(values):
    # row × source × field. Keep the real observation on each row until
    # computing the individual error, then take cross-key medians.
    x = np.asarray(values, dtype=float)
    require(x.ndim == 3 and x.shape[1] == len(SOURCES), "Missing error columns")
    good = np.isfinite(x).all(axis=2)
    common = good.all(axis=1)
    out = {"available": good.sum(axis=0).tolist(), "common": int(common.sum())}
    if not common.any():
        return out
    y = x[common]
    signed = y[:, 1:] - y[:, :1]
    absolute = abs(signed)
    diff = absolute - absolute[:, :1]
    center = np.median(absolute, axis=0)
    out.update(
        real=med(y[:, 0]),
        signed=med(signed),
        absolute=med(absolute),
        change=(center - center[:1]).tolist(),
        paired=med(diff),
        worse=(diff > 1e-8).sum(0).tolist(),
        closer=(diff < -1e-8).sum(0).tolist(),
    )
    return out


def select(rows, band):
    low, high = BANDS[band]
    return [r for r in rows if low <= r["key"] <= high]


def matched(pairs, feature):
    def value(row, k):
        return np.atleast_1d(np.asarray(feature(row[k], k), dtype=float))

    return errors([[value(h, k) - value(l, k) for k in SOURCES] for h, l in pairs])


def over_limit(change, band):
    require(band in BANDS, "Unknown register")
    limits = [0.50 if band == "high" else 0.10, 0.10, 0.10]
    return (np.asarray(change) > limits).tolist()


def spans(group, source, band):
    windows = features.WINDOWS[source]
    result = {}
    for a, b in (
        ("fixed", "fixed"),
        *((v, "fixed") for v in windows[1:]),
        *(("fixed", v) for v in windows[1:]),
        *((v, v) for v in windows[1:]),
    ):
        outcome = matched(group, lambda r, k, real=a, synth=b: r["level"][real if k == "real" else synth])
        require(outcome["common"] == len(group), "Missing onset comparison")
        outcome["over"] = over_limit(outcome["change"], band)
        result[a + "/" + b] = outcome
    return {
        "windows": result,
        "pitch": matched(group, lambda r, k: r["pitch"]),
        "decline": matched(group, lambda r, k: r["decline"]),
        "keys": [a["key"] for a, _ in group],
    }


def spectral(item, metric):
    d = item["band"]
    if metric in ("total", "residual", "selected"):
        p = d[metric][0]
    elif metric == "fade":
        p = d["total"][2] / d["total"][0]
    elif metric in ("persistent", "harmonic", "blind"):
        p = d[metric]
    elif metric in ("decline", "pitch"):
        return item[metric]
    else:
        raise ValueError(metric)
    return features.lines.db(p) if p > 0 else None


def singles(rows):
    result = {"n": len(rows)}
    for metric in (
        "total",
        "selected",
        "persistent",
        "blind",
        "residual",
        "harmonic",
        "fade",
        "pitch",
        "decline",
    ):
        result[metric] = errors([[[spectral(row[k], metric)] for k in SOURCES] for row in rows])
    result["line_fraction"] = med(
        [[r[k]["band"]["persistent"] / r[k]["band"]["total"][0] for k in SOURCES] for r in rows]
    )
    result["counts"] = med([[r[k]["band"]["counts"][1] for k in SOURCES] for r in rows])
    return result


def compare_to_previous(group, previous):
    require(len(group) == previous["n"], "Different R40a stratum")
    for metric, label in (
        ("total", "gap"),
        ("persistent", "persistent"),
        ("blind", "blind"),
        ("residual", "remaining"),
    ):
        x = np.asarray([[spectral(r[k], metric) for k in ("real", "control")] for r in group], dtype=float)
        x = x[np.isfinite(x).all(1)]
        d = x[:, 1] - x[:, 0]
        now = [len(d), float(np.median(d).round(4)) if len(d) else None, int((d < 0).sum())]
        require(previous[label] == now, f"R40a {label} mismatch: {previous[label]} vs {now}")


def times(group):
    result = {}
    for k in SOURCES:
        rows = []
        for r in group:
            z = r[k]
            r0 = z["time"]["fixed"]
            offsets = [t - r0 if t is not None else None for t in z["tone"]["onsets"]]
            rows.append((r["key"], int(z["tone"]["fallback"]), offsets, z["tone"]["early"], r0 - r["t"]))
        entry = result[k] = {"n": len(rows), "nominal": sum(r[1] for r in rows)}
        for j, ratio in enumerate(features.RATIOS):
            valid = [(key, dt[j], early[j]) for key, _, dt, early, _ in rows if dt[j] is not None]
            delays = np.asarray([delta for _, delta, _ in valid])
            early = [db for _, _, db in valid if db is not None]
            entry[str(ratio)] = {
                "missing": len(rows) - len(valid),
                "offset_ms": med(1000 * delays) if len(delays) else None,
                "late_20": [key for key, delta, _ in valid if delta >= 0.020],
                "advance_20": [key for key, delta, _ in valid if delta <= -0.020],
                "prior_relative_db": med(early) if early else None,
            }
    return result


def verify_main(pairs, old, band):
    new = pairs["windows"]["fixed/fixed"]
    # First field here is the absolute attack measure. R44b used it last.
    order = [measure.models.NAMES.index(k) for k in NAMES]
    expect = np.array(old["absolute"])[order][:, [2, 0, 1]]
    np.testing.assert_allclose(new["absolute"], expect, atol=1e-8, rtol=0, err_msg=band)


def compare_source(selected, source, legacy, old):
    lo, hi = compare.ENDPOINTS[source][0]
    pairs = contrasts.pairs(selected, lo, hi)
    require(len(pairs) == (88 if source == "b1" else 20), "Different development subset")
    keys = {h["key"] for h, _ in pairs}
    out = {"paired": {}, "single": {}, "tone": {}, "pre_event": {}}
    for band, (a, b) in BANDS.items():
        group = [(h, l) for h, l in pairs if a <= h["key"] <= b]
        entry = out["paired"][band] = spans(group, source, band)
        verify_main(entry, old[band], band)
    for level in LEVELS[source]:
        group = [r for r in selected if r.get("dyn", r["v"]) == level]
        strata = out["single"][str(level)] = {}
        for band in BANDS:
            sub = select(group, band)
            if band != "all":
                compare_to_previous(sub, legacy[str(level)][band]["H"])
            strata[band] = singles(sub)
            if source == "maps" and level == "P":
                keep = [r for r in sub if r["key"] in keys]
                require(keep, "Missing pedal-matched keys")
                strata[band + "_matched"] = singles(keep)
        out["tone"][str(level)] = times(select(group, "high"))
        if source == "maps":
            out["pre_event"][str(level)] = {
                "n": len(group),
                "pre_midi": [r["key"] for r in group if r["before"]],
                "early_recorded": [r["key"] for r in group if r["real"]["time"]["fixed"] <= r["t"] - 0.020],
                "early_control": [r["key"] for r in group if r["control"]["time"]["fixed"] <= r["t"] - 0.020],
            }
    return out


def summarize(weak, root):
    start, end, data = measure.replay(root, weak)
    old = read(measure.ORIGINAL)
    legacy = read(measure.HARMONICS)
    out = {
        "id": "R44c",
        "sources": SOURCES,
        "experiments": NAMES,
        "fields": ["strike_db", "body_db", "bright_db"],
        "start": start,
        "end": end,
        "method": ledger.digest(__file__),
    }
    for source in LEVELS:
        lo, hi = compare.ENDPOINTS[source][0]
        ref = old["effects"][source]["spans"][f"{lo}-{hi}"]
        out[source] = compare_source([r for r in data if r["set"] == source], source, legacy[source], ref)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("weak", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    result = summarize(a.weak, a.root)
    ledger.write_new(a.out, result)
    for name in LEVELS:
        print(name, result[name]["paired"]["high"]["windows"]["fixed/fixed"]["change"])
    print(ledger.digest(a.out))
