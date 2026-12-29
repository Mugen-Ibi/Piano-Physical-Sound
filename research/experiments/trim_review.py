"""R32 validation, frozen treatment checks, native coefficient and passage audit."""
import argparse
import csv
from dataclasses import asdict
import json
import math
from pathlib import Path
from statistics import fmean

from research import compare
from research.experiments import trim, trim_metrics
from research.framework import provenance as ledger


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def change(table, field):
    return table[field]["change"]


def combine_gate(pianos):
    errors = []
    for instrument, data in pianos.items():
        whole = data["full"]
        for key, limit in (("level", .1), ("mean_erb_mae", .05), ("late", .05)):
            if change(whole, key) > limit:
                errors.append([instrument, key, change(whole, key)])
        for label, region in data["regions"].items():
            if region["keys"] >= 20 and change(region, "level") > .2:
                errors.append([instrument, label, change(region, "level")])
    return errors


def remove_gate(pianos):
    case = pianos["BiVib"]
    require(case["affected"]["n"] == 40 and case["neighbor"], "Expected all four B1 keys")
    failures = []
    if change(case["affected"], "level") >= 0:
        failures.append("B1 level")
    if case["neighbor"]["change"] >= 0:
        failures.append("B1 neighbor")
    for key in ("mean_erb_mae", "late"):
        if change(case["affected"], key) > .1:
            failures.append("B1 " + key)
    for key, data in pianos.items():
        if key != "BiVib" and data["affected"]["n"] and change(data["affected"], "level") > .35:
            failures.append(key + " level")
    return failures


def scan(folder):
    """Hold all other prepared scale quantities bit-for-bit fixed."""
    rows, digests = {}, {}
    for name in trim.VARIANTS:
        path = folder/name
        trial = json.loads((path/"probe.json").read_bytes())
        require(trial["model"]["source"]["commit"] == trim.REV and
                trial["model"]["changes"] == list(map(asdict, trim.edits(name))), "Variant mismatch")
        require(trial["export"]["scale"] == ledger.digest(path/"scale.csv"), "Modified scale")
        digests[name] = dict(scale=trial["export"]["scale"], trace=ledger.digest(path/"probe.json"),
                            patch=trial["model"]["patch_sha256"])
        with (path/"scale.csv").open(newline="", encoding="ascii") as f:
            rows[name] = list(csv.DictReader(f))
        require([int(x["key"]) for x in rows[name]] == list(range(21, 109)), "Missing key")
    values = {}
    common = None
    for name, data in rows.items():
        values[name] = [float(row.pop("trim")) for row in data]
        if common is None:
            common = data
        require(common == data, "Changed unrelated scale coefficient")
    levels = {name: [20 * math.log10(y / x) for x, y in zip(values["base"], v, strict=True)]
              for name, v in values.items()}
    require({k for k, v in enumerate(levels["smooth"], 21) if v != 0} == trim_metrics.LOCAL,
            "Unexpected number of local edits")
    return dict(digests=digests, first_midi=21, relative=values,
                delta_db={k: dict(peak=max(map(abs, v)), mean=fmean(map(abs, v)),
                                   peak_key=21+max(range(88), key=lambda i: abs(v[i])),
                                   values=[round(x, 8) for x in v]) for k, v in levels.items()})


def secondary(study, split, name, root):
    names = [f"R32-{v}-ensemble-{split}" if study == "ensemble" else f"R32-{study}-{split}-{v}"
             for v in ("base", name)]
    data = compare.compare(*names, root)
    for side, key in zip(("before", "after"), ("base", name), strict=True):
        trial = json.loads((root/data[side]["id"]/"start.json").read_bytes())
        settings = trial["settings"]
        require(data[side]["revision"] == trim.REV and
                settings["variant"]["changes"] == list(map(asdict, trim.edits(key))), "Treatment changed")
    require(data["before"]["render"] == data["after"]["render"], "Treatment includes controls")
    if study == "maps":
        data["result"].pop("options")
        data["result"]["results"] = {name: dict(n=r["n"], flagged=r["flagged"], all=r["all"])
                                     for name, r in data["result"]["results"].items() if "-" not in name}
    if study == "paired":
        data["result"] = {v: d["110-1110"]["all"] for v, d in data["result"].items()}
    return data


def review(root, probes):
    dev = trim_metrics.report(root, "development")
    locked = json.loads((ledger.ROOT/"research/measurements/rd07/r32-dev.json").read_bytes())
    require(dev == locked, "Development table or comparator changed")
    name = dev["selected"]
    validation = trim_metrics.report(root, "validation")
    combined = trim_metrics.report(root, "combined")
    screens = dict(development=combine_gate(dev["results"][name]),
                   validation=combine_gate(validation["results"][name]),
                   combined=combine_gate(combined["results"][name]),
                   removal_validation=remove_gate(validation["results"]["smooth"]),
                   removal_combined=remove_gate(combined["results"]["smooth"]))
    supplemental = {f"{metric}-{split}": secondary(metric, split, name, root)
                    for metric in ("maps", "paired", "ensemble") for split in ("dev", "check")}
    return dict(schema=1, selected=name, review=ledger.digest(__file__), checks_failed=screens,
                validation=validation, combined=combined["results"], native=scan(probes), other=supplemental)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probes", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--root", type=Path, default=ledger.RUNS)
    args = parser.parse_args()
    results = review(args.root, args.probes)
    ledger.write_new(args.output, results)
    print(results["selected"], results["checks_failed"])
