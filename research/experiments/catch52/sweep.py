"""R52b. Scan every note-off frame near the old and candidate capture boundaries."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.tap48f import probe as ref
from research.framework import native, render
from research.framework import provenance as p

from . import model

Event = native.Event
require = ref.cohort.require
RATES = (44100, 48000, 88200, 96000)
REFERENCE = p.ROOT / "artifacts/rd07/tap48f/f2/rows.json"
PIN = "ed6a57b1ca14498c4562719ea9e751d15fb5a864073ba59caff01a59642ae04a"


def intervals(rate):
    old = round(rate * 0.036)
    return range(old - round(rate * 0.006) - 3, old + 4)


def audio(engine, rate, gap, key=90, other=0, v=80, w=80, cc=0, chunk=native.MAX_FRAMES):
    s = rate // 4
    events = [
        Event.cc(0, 64, cc),
        Event.on(round(0.1 * rate), key, v),
        Event.off(s - gap, key),
        Event.on(s, key + other, w),
    ]
    engine.reset()
    x = render.schedule(engine, round(rate * 0.45), events, chunk=chunk)
    require(np.isfinite(x).all() and np.max(abs(x)) < 1, "Invalid waveform")
    return x


def scan(library, rate):
    previous = None
    rows = []
    s = rate // 4
    with native.Engine(native.Library(library), rate, "avx2") as engine:
        for g in intervals(rate):
            x = audio(engine, rate, g)
            digest = sha256(x.astype("<f4").tobytes()).hexdigest()
            entry = {"gap": g, "pcm": digest}
            if previous is not None:
                require(np.array_equal(previous[: s - g], x[: s - g]), "Changed before release")
                diff = x[s:].astype(float) - previous[s:]
                entry.update(post=ref.db(ref.rms(diff)), peak=ref.db(abs(diff).max()))
            rows.append(entry)
            previous = x
    return rows


def historical(library):
    require(p.digest(REFERENCE) == PIN, "Different R48f")
    old = json.loads(REFERENCE.read_bytes())
    rows = {}
    with native.Engine(native.Library(library), 48000, "avx2") as e:
        for key in ref.KEYS:
            for cc in (0, 127):
                for step in (0, 1):
                    for gap in ref.GAPS:
                        name = f"{key}/{cc}/{step}/{gap}"
                        x = audio(e, 48000, gap, key, step, cc=cc)
                        rows[name] = sha256(x.astype("<f4").tobytes()).hexdigest()
    return [name for name, digest in rows.items() if old["hashes"][name] != digest]


def cases(root, model_name):
    library, _ = model.SUITE.inspect(root / "engines", model_name)
    different = historical(library)
    require(
        all(
            int(x.split("/")[0]) >= 71 and x.split("/")[2] == "0" and int(x.split("/")[3]) <= 1728
            for x in different
        ),
        "Unexpected change away from the transition",
    )
    if model_name == "control":
        require(not different, "Historical baseline")
    output = {str(fs): scan(library, fs) for fs in RATES}
    return {"old": different, "scan": output}


def run(root, path):
    start = time.monotonic()
    files, models = model.SUITE.instruments(root / "engines")
    with ThreadPoolExecutor(4) as pool:
        rows = dict(zip(files, pool.map(lambda n: cases(root, n), files), strict=True))
    for name, data in rows.items():
        span = int(name[-1]) if name != "control" else 0
        worst = []
        for rate, items in data["scan"].items():
            gate = round(0.036 * int(rate))
            contact = round(0.001 * span * int(rate))
            for x, y in zip(items, rows["control"]["scan"][rate], strict=True):
                if not gate - contact < x["gap"] <= gate or name == "control":
                    require(x["pcm"] == y["pcm"], f"Unexpected change at {rate} {name} {x['gap']}")
            ranked = [(x["post"], x["gap"]) for x in items if x.get("post") is not None]
            peak, at = max(ranked)
            worst.append([round(peak, 2), at - gate, round(next(a for a, b in ranked if b == gate + 1), 2)])
        print(name, len(data["old"]), worst, flush=True)
    require(models == model.SUITE.instruments(root / "engines")[1], "Changed build")
    data = {
        "study": "R52b",
        "cases": rows,
        "models": models,
        "R48f": PIN,
        "host": p.environment(),
        "scripts": {
            Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f)
            for f in (__file__, ref.__file__, native.__file__, render.__file__)
        },
    }
    if not path.exists():
        p.write_new(path, data)
    require(json.loads(path.read_bytes()) == data, "Sweep drift")
    print(p.digest(path), time.monotonic() - start)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    run(a.root, a.out)
