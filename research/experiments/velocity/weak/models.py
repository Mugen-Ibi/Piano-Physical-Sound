"""Build the R44b touch-law controls against the frozen integrated engine."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from ..law import models as prior

ID = "R44b"
PLAN = ledger.ROOT / "docs/rd07/weak-response-plan.md"
SOURCE = prior.SOURCE
NAMES = ("control", "shift", "edge", "curve", "joint")
# Scope is one additive term only. Removing the left parent term (strong
# transmission) would break the exact unshifted equality above velocity 32.
ATTENUATION = " - .43f * ease((32.f - velocity) / 31.f)"
LINEAR = "const float amp = 3.f * (felt.power - 1) / (felt.power + 1);"
QUADRATIC = """const float beta = (felt.power - 1) / (felt.power + 1);
        const float amp = 6.f * beta * beta;"""


def edits(name):
    if name not in NAMES:
        raise ValueError(name)
    if name == "control":
        return []
    if name in ("curve", "joint"):
        (item,) = prior.edits("graded")
        if item.after.count(LINEAR) != 1:
            raise ValueError("Old graded work law changed")
        launch = variant.Edit(item.path, item.before, item.after.replace(LINEAR, QUADRATIC))
    else:
        (launch,) = prior.edits("shift")
    changes = [launch]
    if name in ("edge", "joint"):
        changes.append(variant.Edit("parameters/touch.h", ATTENUATION, ""))
    return changes


def design(name):
    return {
        "id": ID,
        "name": name,
        "plan": ledger.digest(PLAN),
        "script": ledger.digest(__file__),
        "anchor": ledger.digest(prior.__file__),
        "builder": ledger.digest(variant.__file__),
    }


def inspect(folder, name):
    path = folder / name
    stamp = variant.identity(path)
    if (
        json.loads((path / "model.json").read_bytes()) != design(name)
        or stamp["source"]["commit"] != SOURCE
        or stamp.pop("changes") != list(map(asdict, edits(name)))
    ):
        raise ValueError(f"Changed design in {name}")
    library = variant.verify(path)
    return library, {"engine": ledger.digest(library), "variant": stamp, "model": design(name)}


def instruments(folder):
    paths, records = {}, {}
    for name in NAMES:
        paths[name], records[name] = inspect(folder, name)
    return paths, records


def make(folder, name, jobs):
    record = design(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=jobs)
    if record != design(name):
        raise ValueError("Design changed during build")
    ledger.write_new(folder / name / "model.json", record)
    return inspect(folder, name)[0]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--names", nargs="+", choices=NAMES, default=NAMES)
    p.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    a = p.parse_args()
    if len(set(a.names)) != len(a.names):
        p.error("Each instrument needs a new directory")
    with ThreadPoolExecutor(a.parallel) as pool:
        for path in pool.map(lambda k: make(a.folder, k, a.jobs), a.names):
            print(path, flush=True)
