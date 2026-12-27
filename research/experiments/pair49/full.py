"""R49b2. Isolate passive-bank retirement in the benchmark, including a stock replay."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.strike48 import cohort as h
from research.framework.suite import Suite
from research.framework.variant import Edit

from . import check, model

EXACT = Edit(
    "physics/receivers.h",
    """dsp::Vec4 energy = _mm_add_ps(_mm_mul_ps(x, x), _mm_mul_ps(v, v));
        return _mm_movemask_ps(_mm_cmpgt_ps(energy, _mm_set1_ps(1.e-24f))) == 0;""",
    """const auto z = _mm_setzero_ps();
        return _mm_movemask_ps(_mm_and_ps(_mm_cmpeq_ps(x, z), _mm_cmpeq_ps(v, z))) == 15;""",
)
SUITE = Suite(
    "R49b2",
    model.SUITE.source,
    (("control", ()), ("reference", (EXACT,)), *((n, (EXACT, *ops)) for n, ops in model.SUITE.treatments[1:])),
    (Path(__file__), Path(model.__file__), Path(check.__file__), Path(__file__).with_name("full.md")),
)


def run(root, verify):
    folder = root / "engines"
    if not verify:
        SUITE.build_all(folder, 3, 2)
    check.check(root, SUITE, "reference")
    control = reference = {}
    for label in SUITE.names:
        tracks = h.run(root / label, folder, SUITE, label, repeat=True, verify=verify)
        hashes = {t["id"]: t["synth"] for t in tracks}
        if label == "control":
            control = hashes
        elif label in ("reference", "coincident"):
            worst = 0
            for t in tracks:
                key = t["id"]

                def wave(name, key=key):
                    return np.load(root / name / (key + ".npy"), allow_pickle=False)

                test = wave(label)
                if label == "coincident" and not np.array_equal(test, wave("reference")):
                    raise ValueError(("Changed null", key))
                worst = max(worst, float(np.abs(test - wave("control")).max()))
            print(label, "peak", worst, "changed PCM", sum(control[k] != d for k, d in hashes.items()))
            if label == "reference":
                reference = hashes
            elif hashes != reference:
                raise ValueError("Coincident PCM changed")
    for label in SUITE.names[1:]:
        print(label, sha256((root / label / "done.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.root, args.verify)
