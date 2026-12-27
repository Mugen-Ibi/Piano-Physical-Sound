"""R40c. One isolated R31p build per touch or shift hypothesis."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

PLAN = ledger.ROOT / "docs/rd07/velocity-coupling-plan.md"
SOURCE = "343395634626770e59993156249754617a36f763"
# amplitude, pressure used for stiffness, pressure used for speed.
# 'pressure' here is a dimensionless index, not a contact stress in Pa.
DESIGN = {
    "control": ("unchanged", False, False),
    "command": ("fixed", False, False),
    "felt": ("fixed", True, False),
    "speed": ("fixed", False, True),
    "work": ("fixed", True, True),
    "shift": ("off", True, True),
    "graded": ("graded", True, True),
    "graded-c": ("graded", False, False),
}
MODELS = tuple(DESIGN)
UNSHIFTED = {"control": ("shift",), "work": ("command", "felt", "speed"), "graded": ("graded-c",)}
ANCHOR = """        const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, velocity, soft, pressure);"""


def edits(name):
    family, for_k, for_v = DESIGN[name]
    if name == "control":
        return []
    values = [
        "const float cmd = launchPressure(velocity);",
        "const float initial = launchSpeed(speeds, velocity, 0.f, cmd);",
        "const float effective = 11.f - 7.5f * ((midi - 21) / 87.f);",
        "const float q2 = 2.f * 9.80665f * .002f * (effective + 1.5f) / (effective + 1.f);",
    ]
    if family != "off":
        amount = "1.5f" if family == "fixed" else "3.f * (felt.power - 1) / (felt.power + 1)"
        values.extend(
            [
                "const float slack = std::max(0.f, 1 - initial * initial / q2);",
                f"const float amp = {amount};",
                "const float h = initial * std::sqrt(1 + amp * slack * slack);",
            ]
        )
    else:
        values.append("const float h = initial;")
    if for_v or for_k:
        values.append("const float ratio = h * h / (h * h + q2);")
    values.extend(
        [
            "const float pressure = " + ("ratio;" if for_k else "cmd;"),
            "vh = h * (1 - mix(.12f, .24f, " + ("ratio" if for_v else "cmd") + ") * soft);",
        ]
    )
    return [variant.Edit("physics/strings.cpp", ANCHOR, "\n".join("        " + s for s in values))]


def configuration(name):
    return {
        "experiment": "R40c",
        "name": name,
        "factors": list(DESIGN[name]),
        "protocol": ledger.digest(PLAN),
        "version": ledger.digest(__file__),
    }


def check(folder, name):
    path = folder / name
    stamp = variant.identity(path)
    if (
        json.loads((path / "law.json").read_bytes()) != configuration(name)
        or stamp["source"]["commit"] != SOURCE
        or stamp["changes"] != list(map(asdict, edits(name)))
    ):
        raise ValueError("Changed work/pressure law")
    return variant.verify(path)


def identities(folder, names=MODELS):
    libs, labels = {}, {}
    for name in names:
        libs[name] = check(folder, name)
        tag = variant.identity(folder / name)
        tag.pop("changes")
        labels[name] = {"engine": ledger.digest(libs[name]), "variant": tag, "law": configuration(name)}
    return libs, labels


def make(folder, name, jobs):
    record = configuration(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=jobs)
    if record != configuration(name):
        raise ValueError("Protocol changed")
    ledger.write_new(folder / name / "law.json", record)
    return name, check(folder, name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--names", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    a = parser.parse_args()
    with ThreadPoolExecutor(a.parallel) as pool:
        for k, path in pool.map(lambda n: make(a.folder, n, a.jobs), a.names):
            print(k, path, flush=True)
