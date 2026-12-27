"""R51c. Factorial timing tests on the same single-course bank as R51b."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from research.framework import observation
from research.framework import provenance as p
from research.framework.variant import Edit

from . import model

HERE = Path(__file__).resolve().parent
RECIPE = HERE.parent / "velocity/wire45/CMakeLists.txt"
FIELDS = [
    "case",
    "hit",
    "input",
    "n",
    "x",
    "clearance",
    "first",
    "last",
    "loaded",
    "intervals",
    "peak",
    "impulse",
    "momentum",
    "velocity",
    "open",
    "before",
    "remaining",
]
KEYS = (21, 27, 36, 45, 53, 54, 63, 66, 69, 72, 84, 93, 96, 108)
SPEEDS = (8, 15, 32, 67, 112)
TIMES = (75, 110, 170, 350)
GAPS = (5, 18, 36, 58)


def grid():
    for key, v, pedal in product(range(21, 109), (1, 8, 32, 67, 112, 127), (0, 1)):
        yield key, v, 120 * 48, 40 * 48, pedal
    for key, v, dt, gap, pedal in product(KEYS, SPEEDS, TIMES, GAPS, (0, 1)):
        yield key, v, dt * 48, gap * 48, pedal
    for key, v, dt in product(KEYS, SPEEDS, (2, 13)):
        yield key, v, dt * 48, 0, 1


def setup(root, name, out):
    model.SUITE.inspect(root / "engines", name)
    cmake = Edit("cmake", '"${CMAKE_BINARY_DIR}/source/engine"', '"${REF}"').apply(
        RECIPE.read_text(encoding="utf8")
    )
    sources = {"CMakeLists.txt": cmake.encode(), "witness.cpp": (HERE / "flight.cpp").read_bytes()}
    scripts = [Path(__file__), HERE / "model.py", HERE / "observation.md", HERE / "flight.cpp", RECIPE]
    tests = "".join(" ".join(map(str, (tag, *q))) + "\n" for tag, q in enumerate(grid())).encode("ascii")
    return (
        root / "engines" / name,
        out / name,
        scripts,
        sources,
        tests,
        "R51c-" + name,
        {"witness": ["hits.txt"]},
    )


def inspect(root, name, out):
    observation.verify(*setup(root, name, out))
    data = np.loadtxt(out / name / "hits.txt", dtype=float)
    count = len(list(grid()))
    if not (
        data.shape == (count * 2, len(FIELDS))
        and np.isfinite(data).all()
        and np.array_equal(data[:, 0], np.repeat(np.arange(count), 2))
        and np.array_equal(data[:, 1], np.tile([0, 1], count))
    ):
        raise ValueError(name)
    return data.reshape(count, 2, -1)


def study(root, out, build):
    def one(n):
        if build:
            observation.run(*setup(root, n, out), jobs=2)
        return inspect(root, n, out)

    names = model.SUITE.names
    with ThreadPoolExecutor(2) as pool:
        arrays = dict(zip(names, pool.map(one, names), strict=True))
    if not np.array_equal(arrays["control"], arrays["null"]):
        raise ValueError("Contact bypass changed")
    for a, b in [("control", "plane"), ("control", "repeat"), ("relative", "ballistic")]:
        if not np.array_equal(arrays[a][:, 0], arrays[b][:, 0]):
            raise ValueError("Changed isolated strike " + a + " " + b)
    live = np.array([z[2] >= 75 * 48 for z in grid()])
    for n, row in arrays.items():
        d = dict(zip(FIELDS, row.transpose(2, 0, 1), strict=True))
        j = d["impulse"]
        err = np.abs(j - d["momentum"])
        ratio = (j[:, 1] / np.maximum(j[:, 0], 1e-20))[live]
        print(
            n,
            (d["first"][live] < 0).sum(),
            (d["clearance"] < 0).sum(),
            (err[live] > 1e-8 + 1e-4 * j[live]).sum(),
            err[live].max(),
            d["peak"].max(),
            np.percentile(ratio, [1, 50, 99]),
            p.digest(out / n / "hits.txt")[:16],
            flush=True,
        )
    return arrays


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("root", type=Path)
    arg.add_argument("out", type=Path)
    arg.add_argument("--build", action="store_true")
    a = arg.parse_args()
    study(a.root, a.out, a.build)
