"""Pair development-only field v1 runs with the same instrument as the dynamic sweep."""
from pathlib import Path

from research.compare import load_trial, check
from research.framework import provenance as ledger, variant
from research.experiments import trim_metrics
from research.reproduce import canonical


def flags(piano):
    full = piano["full"]
    rules = {"level": .10, "mean_erb_mae": .05, "late": .05}
    fail = [k for k, limit in rules.items() if full[k]["change"] > limit]
    for region, records in piano["regions"].items():
        if records["keys"] >= 20 and records["level"]["change"] > .20:
            fail.append(region + "_level")
    return fail


def study(prefix, root, paths, runs=ledger.RUNS):
    records, identity = {}, {}
    for name, dll in paths.items():
        data, info = load_trial(f"{prefix}-field-dev-{name}", runs)
        model = variant.identity(Path(root)/name)
        check(info["study"] == "field" and info["split"] == "dev" and info["method"] == "memory"
              and info["render"]["backend"] == "avx2" and info["engine"] == ledger.digest(dll)
              and info["variant"] == model["patch_sha256"] and info["revision"] == model["source"]["commit"]
              and info["metric"] == ledger.digest(ledger.ROOT/"research/tools/field_study.py"), "Changed configuration")
        records[name], identity[name] = data, info
    base = records.pop("control")
    results = {}
    for name, case in records.items():
        stats = trim_metrics.analyze(trim_metrics.paired(base, case))
        check({k: v["full"]["n"] for k, v in stats.items()} == {"Iowa": 44, "Plath": 59}, "Expected dev only")
        for value in stats.values():
            value["hold"] = flags(value)
            del value["affected"]  # Region of interest is the full development group.
        results[name] = stats
    return dict(records=identity, baseline=canonical(base["rows"]),
                method=ledger.digest(trim_metrics.__file__), script=ledger.digest(__file__), results=results)
