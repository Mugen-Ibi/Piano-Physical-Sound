"""Join R40c synthesis, release-test and development measurements."""

import argparse
from pathlib import Path

from research.framework import provenance as ledger

from . import acoustic_metrics, diagnostics, models


def audit(parent, prefix, runs=ledger.RUNS):
    native, launches = diagnostics.describe(parent)
    signal = acoustic_metrics.evaluate(parent, prefix, launches, runs)
    dynamic = {}
    for name, reasons in native["flags"].items():
        arm = next(key for key, aliases in models.UNSHIFTED.items() if name == key or name in aliases)
        if arm == "control":
            alerts = []
        else:
            alerts = signal["holds"][arm]
        dynamic[name] = {"native": reasons, "unshifted": arm, "audio": alerts}
    return {
        "id": "R40c",
        "script": ledger.digest(__file__),
        "protocol": ledger.digest(models.PLAN),
        "validation": "development only",
        "results": dynamic,
        "tests": native,
        "acoustic": signal,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("parent", type=Path)
    p.add_argument("prefix")
    p.add_argument("output", type=Path)
    p.add_argument("--runs", type=Path, default=ledger.RUNS)
    args = p.parse_args()
    audit_data = audit(args.parent, args.prefix, args.runs)
    ledger.write_new(args.output, audit_data)
    print(audit_data["results"])
