"""R45d. Act only on the eight frame poles with the original high-frequency loss law."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from ..grid import require
from ..weak import models as parent

ID = "R45d"
PLAN = ledger.ROOT / "docs/rd07/frame-loss-plan.md"
SOURCE = parent.SOURCE
NAMES = ("control", "mute", "continue", "plate", "equal")
FIRST = "float loss = f < 1200 ? 5.45f + .017f * f : 2.7f + .00035f * f;"
SECOND = "tune(i, f, dt, loss, 1 / std::sqrt(1 + f * f / 270000.f), .73f * std::sin(.021f * f));"
PLATE = FIRST.replace("2.7f + .00035f * f", "pi * f * .02f")
ENERGY = """float levelScale = 1 / std::sqrt(1 + f * f / 270000.f);
        if (f >= 1200) {
            // Unit initial displacement. Sum exp(-2*a*n*dt) * sin(n*w)^2 from n=1.
            const double w = 2.0 * pi * f * dt;
            const double u = 1 - std::cos(2 * w);
            auto energy = [&](float a) {
                const double q = std::exp(-2.0 * a * dt);
                return q * (1 + q) * u / (2 * (1 - q) * ((1 - q) * (1 - q) + 2 * q * u));
            };
            levelScale *= float(std::sqrt(energy(2.7f + .00035f * f) / energy(loss)));
        }
        tune(i, f, dt, loss, levelScale, .73f * std::sin(.021f * f));"""


def edits(name):
    require(name in NAMES, name)
    if name == "control":
        return []
    if name == "mute":
        source = FIRST + "\n        " + SECOND.replace("dt, loss, 1 /", "dt, loss, f >= 1200 ? 0.f : 1 /")
    elif name == "continue":
        source = "float loss = 5.45f + .017f * f;\n        " + SECOND
    else:
        source = PLATE + "\n        " + (ENERGY if name == "equal" else SECOND)
    return [variant.Edit("physics/returns.h", FIRST + "\n        " + SECOND, source)]


def design(name):
    return {
        "id": ID,
        "name": name,
        "plan": ledger.digest(PLAN),
        "builder": ledger.digest(variant.__file__),
        "script": ledger.digest(__file__),
        "source": SOURCE,
    }


def inspect(folder, name):
    path = folder / name
    stamp = variant.identity(path)
    require(
        stamp["source"]["commit"] == SOURCE
        and stamp["changes"] == list(map(asdict, edits(name)))
        and json.loads((path / "model.json").read_bytes()) == design(name),
        "changed treatment",
    )
    library = variant.verify(path)
    return library, {"engine": ledger.digest(library), "model": design(name), "variant": stamp}


def instruments(folder):
    data = {name: inspect(folder, name) for name in NAMES}
    return ({k: v[0] for k, v in data.items()}, {k: v[1] for k, v in data.items()})


def build(folder, name, workers):
    record = design(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=workers)
    require(record == design(name), "design changed during build")
    ledger.write_new(folder / name / "model.json", record)
    return inspect(folder, name)[0]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    parser.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--names", nargs="+", choices=NAMES, default=NAMES)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    require(len(set(args.names)) == len(args.names), "Repeated treatment")
    if not args.verify:
        with ThreadPoolExecutor(args.parallel) as pool:
            for path in pool.map(lambda name: build(args.folder, name, args.jobs), args.names):
                print(path, flush=True)
    for name in args.names:
        print(name, inspect(args.folder, name)[1]["engine"])
