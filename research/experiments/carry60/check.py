"""Physical and numerical nulls for a single tapped course, then a mixture."""

import argparse
from pathlib import Path

import numpy as np

from research.framework import provenance as p
from research.framework.native import Engine, Event, Library
from research.framework.render import schedule

from .model import SUITE
from .trace import FUND, RAIL, Window, capture, project, require


def norm(y):
    return np.linalg.norm(y.astype(np.float64))


def check(control, lib, backend):
    keys = (31, 34, 37, 42, 75)
    interval = Window(0, 60000, 2400, 24000, 28400, keys)
    seq = [Event.cc(0, 64, 127), Event.on(0, 31, 91), Event.off(24000, 31), Event.on(28400, 31, 82)]
    seq.extend(Event.on(29100 + 300 * j, key, 75 + 3 * j) for j, key in enumerate(keys[1:]))
    seq += [Event.off(39600, k) for k in keys]
    seq.extend([Event.cc(40000, 64, 32), Event.cc(51500, 64, 0)])
    with Engine(control, 48000, backend) as original:
        original.reset()
        before = schedule(original, interval.stop, seq)
    records = {
        c: capture(lib, seq, interval, c, backend) for c in ("baseline", "unity", "foot", "wire", "both")
    }
    base = records["baseline"]
    require(np.array_equal(before, base.wave), "Instrumentation changed a sample")
    for attr in ["channels", "mix", "wave"]:
        require(np.array_equal(getattr(base, attr), getattr(records["unity"], attr)), "Gain unity")
    for k, r in records.items():
        require(np.array_equal(base.channels[1:], r.channels[1:]), "Neighboring active string affected")
        require(np.array_equal(base.mix[:, RAIL], r.mix[:, RAIL]), "Shared rail changed")
        i = interval.drop if k == "foot" else interval.wash
        require(np.array_equal(base.wave[:i], r.wave[:i]), "Acausal response")
    stop = interval.until - 1
    gain = {
        c: 20 * np.log10(norm(r.channels[0, stop, FUND]) / norm(base.channels[0, stop, FUND]))
        for c, r in records.items()
    }
    require(-4.6 < gain["foot"] < -3 and abs(gain["wire"] + 0.941) < 0.02, "Attenuation check")
    require(abs(gain["both"] - gain["foot"] - gain["wire"]) < 0.12, "Combined loss")
    joined = project(lib, 0, base.mix)
    layers = [project(lib, k, x) for k, x in zip(keys, base.channels, strict=True)]
    relative = norm(joined - sum(layers)) / norm(joined)
    require(relative < 1e-4, "Projection closure")
    # Feed one turn of a held chord with the pedal up and no key-off in the window.
    other = Window(5000, 19999, 8105, 8106, 15900, keys)
    chord = [Event.on(0, k, 90) for k in keys]
    a, b = (capture(lib, chord, other, c, backend) for c in ["baseline", "foot"])
    require(np.array_equal(a.wave, b.wave) and np.array_equal(a.channels, b.channels), "Held-key leakage")
    require(
        np.array_equal(a.channels, capture(lib, chord, other, "unity", backend).channels),
        "Parameter carry-over",
    )
    return {
        "relative": relative,
        "gain": gain,
        "frames": len(before),
        "samples_changed": int((before != base.wave).sum()),
    }


def run(root):
    files, _ = SUITE.instruments(root / "engines")
    a, b = Library(files["control"]), Library(files["capture"])
    return {name: check(a, b, name) for name in b.backends() if name != "auto"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--save", type=Path)
    args = parser.parse_args()
    results = run(args.root)
    print(results)
    if args.save:
        p.write_new(args.save, results)
