"""R44b. Preserve old criteria, inspect signed spans, and join the intervention checks."""

import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import compare, contrasts, field
from ..grid import require
from ..law import acoustic_metrics
from ..law import audio as previous
from . import audio, checks, models

NAMES = models.NAMES


def descriptors(row, model):
    r = row[model]
    return [r["level"], r["bright"], r["level"] + r["attack"]]


def interaction(x):
    # x[observation, arm, feature]. The shift response is the zero corner
    # of the factorial design. The first column is the unmodified product.
    _, base, edge, curve, joint = x.transpose(1, 0, 2)
    return joint - curve - edge + base


def effect(x):
    return {
        "n": len(x),
        "signed": contrasts.med(x),
        "absolute": contrasts.med(abs(x)),
        "greater_than_0_10_db": (abs(x) > 0.10).sum(axis=0).tolist(),
    }


def inspect_pairs(group):
    """Preserve unrounded medians for comparisons. No absolute mic-level calibration."""
    require(bool(group), "Missing pairs")
    shape = (len(group), len(NAMES) + 1, 3)
    high, low = (
        np.asarray([[descriptors(pair[end], n) for n in ("real", *NAMES)] for pair in group]) for end in (0, 1)
    )
    require(high.shape == low.shape == shape and np.isfinite([high, low]).all(), "Invalid features")
    span = high - low
    residual = span[:, 1:] - span[:, :1]
    absolute = abs(residual)
    # Single-end raw level lacks absolute calibration. Only the high-band ratio
    # is compared to the recording at a single strike.
    colour = low[:, 1:, 1] - low[:, :1, 1]
    median = np.median(absolute, axis=0)
    return {
        "n": len(group),
        "span_error": contrasts.med(residual),
        "absolute": median.tolist(),
        "change": (median - median[:1]).tolist(),
        "worse": (absolute > absolute[:, :1]).sum(axis=0).tolist(),
        "closer": (absolute < absolute[:, :1]).sum(axis=0).tolist(),
        "interaction_span": effect(interaction(residual)),
        "interaction_absolute": effect(interaction(absolute)),
        "weak_bright": {"signed": contrasts.med(colour), "absolute": contrasts.med(abs(colour))},
        "strong_effect": contrasts.med(high[:, 1:] - high[:, 1:2]),
        "weak_effect": contrasts.med(low[:, 1:] - low[:, 1:2]),
    }


def difference(rows, source, primary):
    selected = [r for r in rows if r["set"] == source]
    changed = {}
    for n in NAMES:
        counts = Counter((r["v"], r[n]["hash"] != r["control"]["hash"]) for r in selected)
        changed[n] = [[v, diff, count] for (v, diff), count in sorted(counts.items())]
    spans = {}
    for lo, hi in compare.ENDPOINTS[source]:
        group = contrasts.pairs(selected, lo, hi)
        require(len(group) == (88 if source == "b1" else 20), "Wrong span count")
        section = spans[f"{lo}-{hi}"] = {}
        for band, (a, b) in compare.BANDS.items():
            pairs = [(h, l) for h, l in group if a <= h["key"] <= b]
            values = inspect_pairs(pairs)
            ref = primary[source][f"{lo}-{hi}"][band]
            require(
                np.array_equal(
                    np.round(np.array(values["absolute"])[:, :2], 6), np.asarray(ref["absolute"])[:, :2]
                ),
                "Wrong feature or contrast",
            )
            strikes = acoustic_metrics.impulses(pairs, NAMES)
            require(
                np.array_equal(strikes["absolute"], np.asarray(values["absolute"])[:, 2]),
                "Wrong initial-level contrast",
            )
            section[band] = values
    return {"changed": changed, "spans": spans}


def flags(dynamic, comparisons, fields, physical):
    out = {}
    for i, name in enumerate(NAMES):
        holds = []
        if physical[name]:
            holds.append("grid")
        gain = []
        for src in ("b1", "maps"):
            lo, hi = compare.ENDPOINTS[src][0]
            main = comparisons[src]["spans"][f"{lo}-{hi}"]
            change = main["all"]["change"][i][:2]
            gain.extend(change)
            require(bool(max(change) > 0.1) == dynamic[src]["holds"][i], "Different acoustic threshold")
            if dynamic[src]["holds"][i]:
                holds.append(src + "_span")
            if main["high"]["change"][i][2] > 0.50:
                holds.append(src + "_high_strike")
            if dynamic[src]["over"][i + 1]:
                holds.append(src + "_peak")
        if i:
            for piano, metrics in fields["results"][name].items():
                holds.extend(piano + "_" + v for v in metrics["hold"])
        out[name] = {"holds": holds, "primary_changes": gain, "follow_up": not holds and min(gain) < -0.50}
    return out


def study(root, prefix, reference, runs=ledger.RUNS):
    tests = checks.describe(root, reference)
    start, end, rows = audio.read(root)
    _, old, original = previous.load(reference / "engines", reference / "audio")
    audio.verify(rows, original)
    dynamic = contrasts.summarize(rows, NAMES)
    comparisons = {src: difference(rows, src, dynamic) for src in ("b1", "maps")}
    paths, _ = models.instruments(root / "engines")
    fields = field.study(prefix, root / "engines", paths, Path(runs))
    require(fields["baseline"] == acoustic_metrics.R32, "Changed R32 control")
    pcm = {n: canonical([r[n]["hash"] for r in rows]) for n in NAMES}
    require(pcm["control"] == pcm["shift"] and len(set(pcm.values())) == 4, "Unexpected waveforms")
    return {
        "id": models.ID,
        "scope": "development",
        "plan": ledger.digest(models.PLAN),
        "script": ledger.digest(__file__),
        "summary_scripts": {
            m.__name__: ledger.digest(m.__file__) for m in (contrasts, acoustic_metrics, previous)
        },
        "tests": tests,
        "sound": {"start": start, "end": end, "reference": old, "hashes": pcm},
        "dynamic": dynamic,
        "fields": fields,
        "effects": comparisons,
        "order": list(NAMES),
        "units": ["level_db", "bright_db", "initial_db"],
        "results": flags(dynamic, comparisons, fields, tests["flags"]),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("prefix")
    p.add_argument("reference", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--runs", type=Path, default=ledger.RUNS)
    a = p.parse_args()
    data = study(a.root, a.prefix, a.reference, a.runs)
    ledger.write_new(a.out, data)
    print(data["results"])
