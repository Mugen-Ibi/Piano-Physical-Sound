"""R38d. In-memory comparison on the two existing R37d development groups."""
import argparse
import json
from pathlib import Path

from research.framework import provenance as ledger, variant
from research.experiments.velocity import compare
from . import capture, measure, variants
from .. import analyze

PLAN = ledger.ROOT / "docs/rd07/coupled-audio-plan.md"


def instruments(parent):
    folder, target = parent/"engines", parent/"probes"
    pre = json.loads((parent/"audit.json").read_bytes())
    if (pre["id"] != "R38c" or pre["script"] != ledger.digest(measure.__file__)
            or pre["analyze"] != ledger.digest(analyze.__file__) or pre["gates"] != measure.GATES):
        raise ValueError("Different numerical study")
    paths, identity = {}, {}
    for key in variants.MODELS:
        paths[key] = variants.verify(folder, key)
        tag = variant.identity(folder/key)
        tag.pop("changes")
        tag.update(before=ledger.digest(parent/"audit.json"), runner=ledger.digest(__file__))
        if key != "control":
            data = pre["summary"][key]
            if data["native"] != capture.verify(folder, target, key):
                raise ValueError("Stale native audit")
            for width in capture.WIDTHS:
                row = data["widths"][width]["all"]
                if not row["diagnostics"] or row["n"] != 3432 or row["changed_runs"]:
                    raise ValueError("Check impact diagnostics before listening or rendering")
        identity[key] = tag
    return paths, identity


def load(parent, target):
    return compare.load(target, "R38d", PLAN, instruments(parent)[1])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 9), default=2)
    a = p.parse_args()
    compare.measure(a.target, "R38d", a.original, PLAN, *instruments(a.folder), jobs=a.jobs)
    record, end, observations = load(a.folder, a.target)
    print(end)
