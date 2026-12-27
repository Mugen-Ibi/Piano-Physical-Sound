"""R43b. Matched span errors, separated by side and by detection method."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from . import sensitivity as s

require = s.require


def scenarios():
    # The real observation always used its own 12% crossing. Do not count aliases twice.
    yield "fixed", 0, 0
    yield "synth.base", 0, 1
    for j, name in enumerate(s.NAMES[2:], 2):
        for side, i, k in (("real", j, 0), ("synth", 0, j), ("both", j, j)):
            yield f"{side}.{name}", i, k


def paired(delta, which_real, which_synth):
    """Use differences of matched keys. Apply the margins before rounding."""
    err = delta[:, 1:, which_synth, :] - delta[:, :1, which_real, :]
    absolute = np.abs(err)
    mae = np.median(absolute, axis=0)
    change = mae - mae[:1]
    inc = absolute - absolute[:, :1]
    return {
        "signed": np.median(err, axis=0),
        "absolute": mae,
        "difference": change,
        "paired_difference": np.median(inc, axis=0),
        "closer": (inc < 0).sum(axis=0),
        "worse": (inc > 0).sum(axis=0),
        "above": change[:, : len(s.LIMITS)] > s.LIMITS,
    }


def evaluate(delta):
    require(
        delta.ndim == 4
        and delta.shape[0] > 0
        and delta.shape[1:] == (1 + len(s.MODELS), len(s.NAMES), len(s.FIELDS))
        and np.isfinite(delta).all(),
        "Incomplete widths",
    )
    require(np.array_equal(delta[:, 0, 0], delta[:, 0, 1]), "Duplicate real origin changed")
    trials = {name: paired(delta, r, m) for name, r, m in scenarios()}
    change = np.stack([x["difference"] for x in trials.values()])
    above = sum(x["above"].astype(int) for x in trials.values())
    status = np.where(above == 0, "none", np.where(above == len(trials), "all", "mixed"))
    return {
        "n": len(delta),
        "above": above.tolist(),
        "status": status.tolist(),
        "range": [bound(change, axis=0).round(6).tolist() for bound in (np.min, np.max)],
        "scenarios": {
            key: {k: (x.round(6) if x.dtype.kind == "f" else x).tolist() for k, x in q.items()}
            for key, q in trials.items()
        },
    }


def crosscheck(results, earlier, law):
    require(
        tuple(earlier["models"]) == s.MODELS[:6]
        and tuple(law["dynamics"]["instruments"]) == (s.MODELS[0], *s.MODELS[-2:]),
        "Model order changed",
    )
    for span, groups in results.items():
        for band, g in groups.items():
            fixed = g["scenarios"]["fixed"]
            primary = earlier["spans"][span][band]
            require(g["n"] == primary["n"], "Changed count")
            for kind in ("absolute", "signed"):
                np.testing.assert_allclose(
                    np.asarray(fixed[kind])[:6],
                    np.asarray(primary[kind])[:, [4, 0, 1, 3]],
                    rtol=0,
                    atol=1.001e-6,
                )
            x = np.asarray(fixed["absolute"])[[0, -2, -1]]
            y = np.asarray(law["dynamics"]["b1"][span][band]["absolute"])
            np.testing.assert_allclose(x[:, 1:], y[:, [0, 1, 3]], rtol=0, atol=1.001e-6)
            if span == "12-111":
                impulses = law["absolute_impulse"]["b1"]["strike"][band]
                np.testing.assert_allclose(x[:, 0], impulses["absolute"], rtol=0, atol=5.01e-7)
                require(
                    np.array_equal(np.asarray(fixed["above"])[[0, -2, -1], 0], impulses["above_half_db"]),
                    "Changed old strike decision",
                )


def inspect(job, root, law, history):
    require(__debug__, "Enable integrity checks")

    def read(p):
        return json.loads(p.read_bytes())

    end = read(job / "finish.json")
    start = read(job / "start.json")
    require(
        end["files"] == {n: ledger.digest(job / n) for n in ("start.json", "windows.npy")}
        and start["setup"] == s.setup(root, law, history)
        and all(
            tuple(start[k]) == v
            for k, v in [("models", s.MODELS), ("detectors", s.NAMES), ("v", s.V), ("fields", s.FIELDS)]
        ),
        "Changed setup or data",
    )
    original = read(root / "summary.json")
    comparison = read(law / "study.json")["acoustic"]
    require(
        start["rows"]
        == {"R42": read(root / "render/finish.json")["rows"], "R40c": comparison["output"]["rows"]},
        "Different recordings or renderer",
    )
    data = np.load(job / "windows.npy", allow_pickle=False)
    require(
        data.shape == (88, len(s.V), 1 + len(s.MODELS), len(s.NAMES), len(s.FIELDS))
        and canonical(data.shape) == end["words"],
        "Changed data shape",
    )
    results = {}
    for lo, hi in s.PAIRS:
        diff = data[:, s.V.index(hi)] - data[:, s.V.index(lo)]
        results[f"{lo}-{hi}"] = {n: evaluate(diff[a - 21 : b - 20]) for n, (a, b) in s.BANDS.items()}
    crosscheck(results, original["paired"]["b1"], comparison)
    return {
        "id": "R43b",
        "development_only": True,
        "script": ledger.digest(__file__),
        "reports": {"R42": ledger.digest(root / "summary.json"), "R40c": ledger.digest(law / "study.json")},
        "manifest": start,
        "finish": end,
        "limits": s.LIMITS.tolist(),
        "scenarios": list(scenarios()),
        "results": results,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("job", "root", "law", "history", "output"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    result = inspect(a.job, a.root, a.law, a.history)
    ledger.write_new(a.output, result)
    print(result["id"], canonical(result["results"]))
