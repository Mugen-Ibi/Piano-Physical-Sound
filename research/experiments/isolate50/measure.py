"""R50e. Test separate force inputs with unchanged notes and raw stereo floats."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly, sosfiltfilt

from research.experiments.low50 import probe as low
from research.experiments.strike48 import listen as l
from research.framework import pcm, render

from .model import SUITE

h, require, p, Event = l.h, l.require, l.p, render.Event
ORIGINAL = {54: 32, 69: 8}
PRIOR = {
    "control": ("a1", "control"),
    "half": ("a1", "half"),
    "joint": ("b1", "map3Half"),
    "map3": ("b1", "map3"),
}
LENGTH = 2 * pcm.RATE
# An identical pair across keys, independent of the two notated timetables.
FRAMES = (24000, 40800, 57600, 72000)


def inputs():
    rows, _ = l.split(h.panels()["r32"]["rows"])
    for key, velocity in ORIGINAL.items():
        r = rows[f"P_S0_M{key}"]
        _, _, (_, events) = h.performance(r)
        early = [e for e in events if e.frame < LENGTH]
        require(
            [e.kind for e in early] == [1, 2, 1, 2, 1] and all(e.number == key for e in early),
            "Different time map",
        )
        yield r["id"], key, velocity, 0, early
    for key, velocity, pedal in product(ORIGINAL, (8, 32, 67), (0, 127)):
        events = [Event(0, 3, 64, pedal)]
        for frame, kind in zip(FRAMES, (1, 2, 1, 2), strict=True):
            events.append(Event(frame, kind, key, velocity if kind == 1 else 0))
        yield f"k{key}v{velocity}p{pedal}", key, velocity, pedal, events


def earlier(root, identifier, name, x):
    run, engine = PRIOR[name]
    group = root.parent / run / engine
    path = group / (identifier + ".npy")
    require(h.read(group / "done.json")["result"]["tracks"][identifier] == p.digest(path), "Old source")
    require(
        np.array_equal(np.load(path, allow_pickle=False)[: len(x)], pcm.legacy(x)[1]),
        f"Old output {identifier} {name}",
    )


def view(x, key, offs):
    f0 = round(440 * 2 ** ((key - 69) / 12))
    y = resample_poly(x, 1, 6, axis=0)
    filtered = sosfiltfilt(low.LOW, y, axis=0)
    out = []
    for frame in offs:
        t = frame / 48
        spectrum = low.spectrum(low.clip(y, t))
        # Causal samples only for the pre-release RMS. No backward filtering.
        out.append(
            {
                "held": low.db(x[frame - 140 * 48 : frame - 45 * 48]),
                "low": low.db(low.clip(filtered, t)),
                "prior": low.db(low.clip(filtered, t, -140, -45)),
                "main": low.band(spectrum, f0 - 20, f0 + 21)[1],
                "middle": low.band(spectrum, 170, 220)[1],
                "post": low.db(x[frame : frame + 180 * 48]),
            }
        )
    return out


def measure(root, engines, item):
    tag, key, v, pedal, events = item
    offs = [e.frame for e in events if e.kind == 2]
    tracks, digests = {}, {}
    for name, model in engines.items():
        model.reset()
        x = render.schedule(model, LENGTH, events)
        require(np.isfinite(x).all() and np.max(abs(x)) < 1, "Bad audio")
        if name in PRIOR and tag.startswith("MAPS"):
            earlier(root, tag, name, x)
        digests[name] = sha256(x.astype("<f4").tobytes()).hexdigest()
        tracks[name] = x.astype(float)
    # A different key return must not change the signal before impact. The
    # earliest landing occurs exactly 36 ms after the corresponding note-off.
    first, second = (frame + 1728 for frame in offs)
    for name, ref, end in [
        ("half", "control", first),
        ("rail", "control", first),
        ("frame", "control", first),
        ("joint", "map3", first),
        ("first", "half", second),
        ("second", "control", second),
    ]:
        require(np.array_equal(tracks[name][:end], tracks[ref][:end]), f"Unexpected early effect {tag} {name}")
    data = {n: view(x, key, offs) for n, x in tracks.items()}
    for n, other in (
        ("half", "control"),
        ("rail", "control"),
        ("frame", "control"),
        ("joint", "map3"),
        ("second", "control"),
        ("first", "control"),
    ):
        data[n + "-diff"] = view(tracks[n] - tracks[other], key, offs)
    return {
        "name": tag,
        "key": key,
        "v": v,
        "pedal": pedal,
        "events": [[e.frame, e.kind, e.number, e.value] for e in events],
        "hashes": digests,
        "values": data,
    }


def run(root):
    files, models = SUITE.instruments(root / "engines")
    banks = {n: render.Batch(f, backend="avx2") for n, f in files.items()}
    engines = {n: m.instance() for n, m in banks.items()}
    cases = [measure(root, engines, item) for item in inputs()]
    require(len(cases) == 14 and SUITE.instruments(root / "engines")[1] == models, "Coverage or build drift")
    output = {
        "study": SUITE.study,
        "models": models,
        "host": p.environment(),
        "engine": banks["control"].descriptor,
        "scripts": {
            str(Path(f).relative_to(p.ROOT).as_posix()): p.digest(f)
            for f in (__file__, low.__file__, l.__file__, h.__file__, pcm.__file__, render.__file__)
        },
        "cases": cases,
    }
    path = root / "isolation.json"
    if not path.exists():
        p.write_new(path, output)
    require(json.loads(path.read_bytes()) == output, "Changed replay")
    print(len(cases), p.digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    run(parser.parse_args().root)
