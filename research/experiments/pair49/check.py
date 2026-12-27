"""Check coincident and single-string nulls before any R49b listening selection."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import native, render
from research.framework import provenance as p
from research.framework.native import Event

from .model import SUITE


def strikes(rate, key):
    def f(t):
        return round(t * rate)

    return [
        Event.cc(0, 64, 127),
        Event.on(0, key, 113),
        Event.off(f(0.11), key),
        Event.cc(f(0.14), 67, 94),
        Event.on(f(0.145), key, 26),
        Event.cc(f(0.21), 64, 48),
        Event.off(f(0.24), key),
        Event.cc(f(0.29), 67, 0),
        Event.on(f(0.34), key, 73),
        Event.off(f(0.5), key),
        Event.cc(f(0.61), 64, 0),
    ]


def check(root, suite=SUITE, reference="control"):
    paths, tags = suite.instruments(root / "engines")
    order = list(paths)
    if reference != "control":
        order.remove("control")
    if order[0] != reference or "coincident" not in order:
        raise ValueError("No null probe")
    record = {
        "builds": {name: v["engine"] for name, v in tags.items()},
        "measures": {Path(f).name: p.digest(f) for f in (__file__, native.__file__, render.__file__)},
        "hashes": {},
    }
    for dsp in ("sse2", "avx2"):
        for rate in (44100, 48000, 96000):
            for label in order:
                path = paths[label]
                with native.Engine(path, rate, dsp) as engine:
                    for key in (21, 27, 34, 45, 60, 75, 81, 97, 108):

                        def play(chunk, rate=rate, key=key):
                            engine.reset()
                            return render.schedule(engine, rate, strikes(rate, key), chunk=chunk)

                        samples = play(257)
                        if (
                            not np.isfinite(samples).all()
                            or not np.any(samples)
                            or not np.array_equal(samples, play(rate))
                        ):
                            raise ValueError((dsp, rate, label, key))
                        token = sha256(samples.astype("<f4").tobytes()).hexdigest()
                        by_key = record["hashes"].setdefault(f"{dsp}/{rate}/{key}", {})
                        by_key[label] = token
                        if (label == "coincident" or key < 29) and token != by_key[reference]:
                            raise ValueError(("Null failed", dsp, rate, label, key))
    if tags != suite.instruments(root / "engines")[1]:
        raise ValueError("Changed build")
    target = root / "signals.json"
    if not target.exists():
        p.write_new(target, record)
    if record != json.loads(target.read_bytes()):
        raise ValueError("Changed signals")
    print(len(record["hashes"]), p.digest(target))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    check(parser.parse_args().root)
