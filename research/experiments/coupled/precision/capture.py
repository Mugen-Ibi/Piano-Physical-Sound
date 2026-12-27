"""Build R38e observers for both vector widths on exactly the R38a grid."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research.framework import observation

from .. import trial
from ..instrument import capture as old
from . import observer, variants

WIDTHS = old.WIDTHS


def project(folder, target, name):
    variants.verify(folder, name)
    deps = [
        __file__,
        variants.__file__,
        variants.PLAN,
        old.__file__,
        trial.__file__,
        observer.__file__,
        old.HERE / "probe.cpp",
        old.HERE / "CMakeLists.txt",
    ]
    sources = {
        "probe.cpp": observer.source().encode("utf8"),
        "CMakeLists.txt": (old.HERE / "CMakeLists.txt").read_bytes(),
    }
    outputs = {"probe_" + w: [w + ".csv", w + ".f64"] for w in WIDTHS}
    return folder / name, target / name, deps, sources, old.grid(), "R38e-" + name, outputs


def verify(folder, target, name):
    return observation.verify(*project(folder, target, name))


def run(folder, target, name, jobs):
    observation.run(*project(folder, target, name), jobs)
    out = verify(folder, target, name)
    return name, out["result"]["elapsed"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--names", nargs="+", choices=variants.MODELS, default=variants.MODELS)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    p.add_argument("--parallel", type=int, default=2, choices=range(1, 5))
    a = p.parse_args()
    with ThreadPoolExecutor(a.parallel) as pool:
        for name, elapsed in pool.map(lambda k: run(a.folder, a.target, k, a.jobs), a.names):
            print(name, elapsed, flush=True)
