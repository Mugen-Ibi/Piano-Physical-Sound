"""R40c. Direct C ABI controls for unshifted equality and dark/bright release paths."""

import argparse
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.framework.native import Engine, Event, Library

from . import models

HZ = 48000
WIDTHS = (60, 100, 140)
LENGTH = HZ // 5
KEYS = tuple(range(21, 109))
EXTREME = (
    21,
    29,
    37,
    44,
    50,
    54,
    60,
    62,
    63,
    64,
    65,
    66,
    67,
    68,
    69,
    70,
    71,
    72,
    76,
    78,
    80,
    83,
    84,
    85,
    86,
    87,
    88,
    89,
    90,
    91,
    92,
    93,
    96,
    100,
    104,
    108,
)


def jobs(phase):
    if phase == "unshifted":
        return list(product((0,), WIDTHS, (100,), KEYS))
    if phase == "endpoints":
        return list(product((0, 64, 127), (100,), (50, 150), EXTREME))
    if phase == "observed":
        return list(product((127,), WIDTHS, (100,), (84, 86, 87, 88, 90)))
    raise ValueError(phase)


def require_equivalence(groups):
    for member, targets in models.UNSHIFTED.items():
        base = groups[member].view(np.uint32)
        for other in targets:
            if not np.array_equal(base, groups[other].view(np.uint32)):
                raise ValueError(f"Unshifted waveform changed in {member} vs {other}")


def calculate(signals, conditions):
    pedal, width, brightness, key = conditions
    if not pedal:
        require_equivalence(signals)
    results = {}
    for name, data in signals.items():
        if data.dtype != np.float32 or data.shape != (127, LENGTH, 2):
            raise ValueError("Incomplete sweep")
        peak = float(np.abs(data).max())
        if not 0.0 < peak <= 0.991:
            raise ValueError("Invalid signal")
        levels = []
        for rows in (data[:, : HZ // 50], data[:, HZ // 50 :]):
            y = np.einsum("ijk,ijk->i", rows, rows, dtype=np.float64) / (rows.shape[1] * 2)
            if not np.all(y > 0.0) or not np.isfinite(y).all():
                raise ValueError("Silent or non-finite strike")
            levels.append((10 * np.log10(y)).tolist())
        results[name] = {"pcm": sha256(data).hexdigest(), "peak": peak, "attack": levels[0], "body": levels[1]}
    return {"soft": pedal, "width": width, "brightness": brightness, "key": key, "results": results}


class Sweep:
    def __init__(self, libraries):
        self.state = threading.local()
        self.dlls = {name: Library(path) for name, path in libraries.items()}

    def engines(self):
        if not hasattr(self.state, "instances"):
            self.state.instances = {name: Engine(dll, HZ, "avx2") for name, dll in self.dlls.items()}
        return self.state.instances

    def run(self, job):
        soft, width, bright, key = job
        events = [(Event.cc(0, 67, soft), Event.on(0, key, v)) for v in range(1, 128)]
        signals = {}
        for name, e in self.engines().items():
            e.set_parameters(brightness=bright / 100.0, dynamics=width / 100.0)
            data = signals[name] = np.empty((127, LENGTH, 2), np.float32)
            for i, pair in enumerate(events):
                e.reset()
                e.process_into(data[i], pair)
        return calculate(signals, job)


def info(folder, phase):
    paths, identity = models.identities(folder)
    return paths, {
        "experiment": "R40c",
        "phase": phase,
        "models": identity,
        "rate": HZ,
        "backend": "avx2",
        "script": ledger.digest(__file__),
        "jobs": list(map(list, jobs(phase))),
    }


def run(folder, phase, target, workers):
    start = time.monotonic()
    target.mkdir(parents=True)
    libraries, design = info(folder, phase)
    ledger.write_new(
        target / "start.json",
        {
            "design": design,
            "workers": workers,
            "stamp": ledger.timestamp(),
            "environment": ledger.environment(),
        },
    )
    batch = Sweep(libraries)
    with (
        (target / "rows.jsonl").open("x", encoding="utf8", newline="\n") as fp,
        ThreadPoolExecutor(workers) as pool,
    ):
        for i, row in enumerate(pool.map(batch.run, jobs(phase))):
            print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=fp, flush=True)
            if i % 10 == 0:
                print(phase, i + 1, len(design["jobs"]), flush=True)
    if info(folder, phase)[1] != design:
        raise ValueError("Changed inputs")
    ledger.write_new(
        target / "finish.json",
        {
            "files": {p: ledger.digest(target / p) for p in ("start.json", "rows.jsonl")},
            "seconds": time.monotonic() - start,
        },
    )


def read(folder, phase, target):
    end = json.loads((target / "finish.json").read_bytes())
    if end["files"] != {p: ledger.digest(target / p) for p in ("start.json", "rows.jsonl")}:
        raise ValueError("Changed input or samples")
    first = json.loads((target / "start.json").read_bytes())
    if info(folder, phase)[1] != first["design"]:
        raise ValueError("Changed sweep configuration")
    rows = []
    with (target / "rows.jsonl").open(encoding="utf8") as stream:
        for line, expected in zip(stream, jobs(phase), strict=True):
            r = json.loads(line)
            if tuple(r[k] for k in ("soft", "width", "brightness", "key")) != expected:
                raise ValueError("Order changed")
            result = r["results"]
            if set(result) != set(models.MODELS):
                raise ValueError("Missing instrument")
            for x in result.values():
                a = np.array([x["attack"], x["body"]])
                if a.shape != (2, 127) or not np.isfinite(a).all() or len(x["pcm"]) != 64:
                    raise ValueError("Bad measurements")
            if not expected[0]:
                for name, same in models.UNSHIFTED.items():
                    if any(result[name] != result[other] for other in same):
                        raise ValueError("Inconsistent unshifted quantities")
            rows.append(r)
    return rows, end


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("phase", choices=("unshifted", "endpoints", "observed"))
    p.add_argument("--workers", type=int, default=2, choices=range(1, 7))
    a = p.parse_args()
    run(a.folder, a.phase, a.target, a.workers)
    rows, end = read(a.folder, a.phase, a.target)
    print(a.phase, len(rows) * 127 * len(models.MODELS), end)
