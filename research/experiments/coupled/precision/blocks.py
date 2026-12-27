"""Run the existing public ABI regression separately for the R38e instruments."""

import argparse
import json
from pathlib import Path

from research.framework import provenance as ledger

from ..instrument import blocks
from . import analysis, variants


def run(root):
    data = json.loads((root / "audit.json").read_bytes())
    if (
        data["id"] != "R38e"
        or data["gates"] != analysis.base.GATES
        or data["script"] != ledger.digest(analysis.__file__)
    ):
        raise ValueError("Expected numerical review first")
    result = {
        "study": "R38e",
        "time": ledger.timestamp(),
        "script": ledger.digest(__file__),
        "metric": ledger.digest(blocks.__file__),
        "parts": blocks.PARTS,
        "audit": ledger.digest(root / "audit.json"),
        "environment": ledger.environment(),
        "results": {},
    }
    for name in variants.MODELS:
        path = variants.verify(root / "engines", name)
        case = data["methods"][name]
        if not all(a["all"]["diagnostics"] for a in case["widths"].values()) or case[
            "native"
        ] != analysis.capture.verify(root / "engines", root / "probes", name):
            raise ValueError("Unverified numerical trial")
        x = result["results"][name] = blocks.measure(path)
        print(name, x["comparisons"], x["failures"], flush=True)
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    a = p.parse_args()
    ledger.write_new(a.target, run(a.folder))
