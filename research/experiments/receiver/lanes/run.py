"""A10k isolated observation, using the frozen A10i models."""

from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from research.experiments.receiver.entry import models
from research.framework import observation, provenance

HERE = Path(__file__).resolve().parent
ROOT = provenance.ROOT / "artifacts/architecture/entry"
ENGINES = ROOT / "i1/engines"
RATES = (44100, 47777, 48000, 88200, 96000)
LENGTHS = (*range(65), 129, 257, 1024)
WORDS = (0, 0x80000000, 1, 0x80000001, 0x007FFFFF, 0x807FFFFF)
RENDER = tuple(product(LENGTHS, (0, 127), (-1,), (0,), (1,)))
INJECT = tuple(product((0, 13, 63), (64, 31, 0), (0, 1), WORDS, (0, 1)))
RELEASE = tuple((1024, 127, -2, key, 1) for key in (21, 60, 88, 89, 108))
GRID = [(r, w, *row) for r, w in product(RATES, (1, 2)) for row in RENDER + INJECT + RELEASE]
NAMES = ("base", "entry", "direct36", "entry36", "off", "zero")


def config(root, name):
    models.verify(ENGINES, name)
    return dict(
        folder=ENGINES / name,
        target=root / name,
        scripts=[__file__, HERE / "PLAN.md", models.__file__],
        sources={f: (HERE / f).read_bytes() for f in ("CMakeLists.txt", "lanes.cpp")},
        stimulus="".join(" ".join(map(str, row)) + "\n" for row in GRID).encode(),
        label="A10k-" + name,
        outputs={"lanes": ["lanes.bin", "coeff.bin"]},
    )


def destination(name):
    if not name.isascii() or not name.isalnum():
        raise ValueError("Expected alphanumeric run name")
    return ROOT / "lanes" / name


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("name")
    root = destination(parser.parse_args().name)
    root.mkdir(parents=True)

    def capture(name):
        observation.run(**config(root, name), jobs=1)
        observation.verify(**config(root, name))
        return name

    with ThreadPoolExecutor(2) as pool:
        for i in range(0, len(NAMES), 2):
            for name in pool.map(capture, NAMES[i : i + 2]):
                print(name, flush=True)
