"""R58b. Timing and spectral balance from verified, onset-locked 1.6 s segments."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.strike48 import listen as l
from research.experiments.wound57 import horizon

from .model import SUITE

h, p, require = l.h, l.p, l.require


def held(row, tracks):
    perf, wav, gesture = h.performance(row)
    t = perf.notes[0][0]
    key = row["keys"][0]
    a, b = row["offsets_ms"]
    fs, x = h.m.fs.read(wav, seconds=6)
    ref = horizon.features(l.crop(x, fs, t + a * 0.001), key)
    by_name = {}
    for name, (batch, index) in tracks.items():
        mark, y = batch.performance(*gesture)
        item = index[row["id"]]
        require(item["synth"] == mark and item["offsets_ms"] == [a, b], "Wave or onset")
        by_name[name] = horizon.features(l.crop(y, h.pcm.RATE, t + b * 0.001), key)
    require(by_name["null"] == by_name["control"], "Coincident wires")
    return {"id": row["id"], "key": key, "real": ref, **by_name}


def compare(root, out):
    engines = root / "engines"
    tracks = {}
    sources = {}
    for name in SUITE.names:
        batch, description = h.provenance(engines, SUITE, name, "NO")
        path = root / "tones" / (name + ".json")
        locked = h.read(path)
        require(locked["engine"] == description, "Model")
        index = {x["row"]["id"]: x["row"] for x in locked["notes"]}
        tracks[name] = (batch, index)
        sources[name] = p.digest(path)
    rows = [r for r in h.panels()["r32"]["rows"] if r["style"] == "NO" and 29 <= r["keys"][0] <= 40]
    require(len(rows) == 12, "Bichords")
    with ThreadPoolExecutor(3) as pool:
        result = list(pool.map(lambda row: held(row, tracks), rows))
    scripts = (__file__, horizon.__file__, horizon.rec.__file__, l.__file__, l.ear.__file__, h.c.__file__)
    info = {
        "study": "R58b-short",
        "panels": sources,
        "scripts": {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in scripts},
        "rows": result,
    }
    if not out.exists():
        p.write_new(out, info)
    require(h.read(out) == info, "Replay")
    print(p.digest(out))

    def values(name, k):
        return np.asarray([v[name][k] for v in result])

    keys = np.array([x["key"] for x in result])
    for name in SUITE.names:
        d = np.abs(values(name, "relative") - values("real", "relative"))
        changes = [d[s, :, j].mean() for s in (keys <= 33, keys >= 36) for j in (slice(1, 4), slice(4, None))]
        print(name, np.round(changes, 3))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    compare(args.root, args.out)
