"""R38e. Numerical attribution with unmodified R38a and R38c gates."""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import analyze as reference
from .. import trial
from ..instrument import capture as old
from ..instrument import measure as base
from . import capture, variants

HANDOFF = base.GATES["wire_error"]
EXTRA = ("switch_energy", "switch_x")


def handoff(rows, name):
    enabled = name[0] in "MH"
    exposure = []
    for r in rows:
        seen = r["handoff"] != -1
        if (
            seen != (enabled and r["active"] < r["frames"])
            or (seen and r["handoff"] != r["active"])
            or ((not seen or name[0] == "M") and any(r[k] != 0 for k in EXTRA))
        ):
            raise ValueError("Unexpected precision change")
        if seen:
            exposure.append(r)
    info = {"n": len(exposure), "over": sum(r["switch_energy"] > HANDOFF for r in exposure)}
    if exposure:
        for key in EXTRA:
            data = np.array([r[key] for r in exposure])
            largest = exposure[int(data.argmax())]
            info[key] = {
                "min": float(data.min()),
                "max": float(data.max()),
                "positive": int((data > 0).sum()),
                "median": float(np.median(data)),
                "magnitude": reference.stats(abs(data)),
                "max_at": [largest[k] for k in (*reference.IDENTITY, "handoff")],
            }
    return info


def summarize(rows, name):
    y = base.summarize(rows)
    y["transition"] = handoff(rows, name)
    y["combined"] = sum(
        any(r[g] > lim for g, lim in base.GATES.items())
        or r["switch_energy"] > HANDOFF
        or r["lost"]
        or r["changed_runs"]
        for r in rows
    )
    y["pass"] = y["diagnostics"] and not y["combined"]
    return y


def compare(rows, old_rows):
    if len(rows) != len(old_rows) or any(
        r[k] != z[k] for r, z in zip(rows, old_rows, strict=True) for k in base.CONTROL
    ):
        raise ValueError("Changed trial")
    result = {}
    for k in (*base.GATES, "area_l1", "bounce_abs"):
        old_values = np.array([r[k] for r in old_rows])
        new_values = np.array([r[k] for r in rows])
        detail = {"lower": int((new_values < old_values).sum()), "higher": int((new_values > old_values).sum())}
        if k in base.GATES:
            lim = base.GATES[k]
            detail.update(
                fixed=int(((old_values > lim) & (new_values <= lim)).sum()),
                new=int(((old_values <= lim) & (new_values > lim)).sum()),
            )
        result[k] = detail
    return result


def baseline(parent, model, width, controls, raw):
    audit = json.loads((parent / "audit.json").read_bytes())
    trial_info = audit["summary"][model]
    if (
        audit["id"] != "R38c"
        or audit["script"] != ledger.digest(base.__file__)
        or audit["gates"] != base.GATES
        or trial_info["native"] != old.verify(parent / "engines", parent / "probes", model)
    ):
        raise ValueError("Unmatched engine baseline")
    rows = base.read(parent / "probes" / model, width, controls, raw)
    if (
        canonical(rows) != trial_info["widths"][width]["hash"]
        or base.summarize(rows) != trial_info["widths"][width]["all"]
    ):
        raise ValueError("Unmatched prior numerical evidence")
    return rows


def evaluate(parent, before, canonical_run):
    begin = time.monotonic()
    started = ledger.timestamp()
    history = trial.verified(canonical_run)
    audit = ledger.digest(before / "audit.json")
    models = {
        n: {"native": capture.verify(parent / "engines", parent / "probes", n), "widths": {}}
        for n in variants.MODELS
    }
    for law in ("1", "3"):
        model = "A" + law
        controls, _ = reference.read(canonical_run, model)
        raw = np.memmap(trial.output_files(canonical_run, model)[1], dtype="<f8", mode="r")
        for width in capture.WIDTHS:
            prior = baseline(before, model, width, controls, raw)
            original = None
            for prefix in variants.PRECISION:
                name = prefix + law
                info = models[name]
                rows = base.read(parent / "probes" / name, width, controls, raw)
                pressure = info["native"]["result"]["outputs"]["probe_" + width]["files"][width + ".f64"]
                if prefix == "D":
                    original = pressure
                if prefix == "H" and pressure != original:
                    raise ValueError("Changed D/H loads before transfer")
                total = summarize(rows, name)
                info["widths"][width] = {
                    "all": total,
                    "against_prior": compare(rows, prior),
                    "hash": canonical(rows),
                    "rate": {
                        str(hz): summarize([r for r in rows if r["rate"] == hz], name) for hz in trial.RATES
                    },
                }
                print(
                    name,
                    width,
                    total["combined"],
                    total["violations"],
                    total["transition"]["over"],
                    total["diagnostics"],
                    flush=True,
                )
    for name, entry in models.items():
        if entry["native"] != capture.verify(parent / "engines", parent / "probes", name):
            raise ValueError("Changed probes")
        hashes = [entry["widths"][w]["hash"] for w in capture.WIDTHS]
        entry["equal_rows"] = hashes[0] == hashes[1]
        files = entry["native"]["result"]["outputs"]
        entry["equal_force"] = len({files["probe_" + w]["files"][w + ".f64"] for w in capture.WIDTHS}) == 1
    if history != trial.verified(canonical_run) or ledger.digest(before / "audit.json") != audit:
        raise ValueError("Changed comparison")
    return {
        "id": "R38e",
        "started": started,
        "elapsed": time.monotonic() - begin,
        "inputs": history["finish"],
        "reference": audit,
        "gates": base.GATES,
        "switch_limit": HANDOFF,
        "script": ledger.digest(__file__),
        "algorithm": ledger.digest(base.__file__),
        "metrics": ledger.digest(reference.__file__),
        "methods": models,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("before", type=Path)
    p.add_argument("canonical_run", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    ledger.write_new(a.out, evaluate(a.parent, a.before, a.canonical_run))
