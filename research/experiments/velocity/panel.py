"""Shared C ABI velocity sweeps. Store levels, waveform digests and changed commands."""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import native, render
from research.framework import provenance as ledger
from research.framework.native import Event

from .grid import read, require
from .law import sweeps


def observe(buffer, ref):
    require(
        buffer.shape == ref.shape == (127, sweeps.LENGTH, 2) and buffer.dtype == ref.dtype == np.float32,
        "Expected a complete stereo velocity sweep",
    )
    levels = []
    cut = sweeps.HZ // 50
    for data in (buffer[:, :cut], buffer[:, cut:]):
        power = np.einsum("ijk,ijk->i", data, data, dtype=np.float64) / (2 * data.shape[1])
        require(np.isfinite(power).all() and np.all(power > 0), "Invalid stereo power")
        levels.append((10 * np.log10(power)).tolist())
    # Signed zeros are different evidence even if the level is unchanged.
    different = np.any(buffer.view(np.uint32) != ref.view(np.uint32), axis=(1, 2))
    return {
        "pcm": sha256(buffer).hexdigest(),
        "peak": float(np.max(np.abs(buffer))),
        "attack": levels[0],
        "body": levels[1],
        "changed": (1 + np.flatnonzero(different)).tolist(),
    }


def render_key(banks, setting):
    soft, width, bright, key = setting
    events = [(Event.cc(0, 67, soft), Event.on(0, key, v)) for v in range(1, 128)]
    ref = None
    output = {}
    for name, bank in banks.items():
        engine = bank.instance()
        engine.set_parameters(dynamics=width / 100, brightness=bright / 100)
        samples = np.empty((127, sweeps.LENGTH, 2), np.float32)
        for destination, pair in zip(samples, events, strict=True):
            engine.reset()
            engine.process_into(destination, pair)
        if ref is None:
            ref = samples
        output[name] = observe(samples, ref)
    return {"setting": setting, "results": output}


def inputs(folder, spec, schedule):
    require(len(set(schedule)) == len(schedule), "Repeated sweep")
    libraries, tags = spec.instruments(folder)
    require(tuple(libraries) == tuple(spec.NAMES) and spec.NAMES[0] == "control", "Expected control first")
    sources = (spec.__file__, sweeps.__file__, render.__file__, native.__file__, __file__)
    return libraries, {
        "id": spec.ID,
        "models": tags,
        "protocol": ledger.digest(spec.PLAN),
        "sources": {Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in sources},
        "backend": "avx2",
        "rate": sweeps.HZ,
        "frames": sweeps.LENGTH,
        "names": list(libraries),
        "schedule": list(map(list, schedule)),
    }


def run(folder, out, spec, schedule, workers):
    start = time.monotonic()
    paths, stamp = inputs(folder, spec, schedule)
    banks = {k: render.Batch(v, backend=stamp["backend"]) for k, v in paths.items()}
    reference = banks["control"].descriptor
    require(
        all(b.descriptor == reference for b in banks.values()) and reference["rate"] == sweeps.HZ,
        "Different settings",
    )
    out.mkdir(parents=True)
    ledger.write_new(
        out / "start.json",
        {
            "time": ledger.timestamp(),
            "workers": workers,
            "environment": ledger.environment(),
            "instrument": {**reference, "encoding": "raw interleaved float32"},
            "design": stamp,
        },
    )
    with (
        (out / "rows.jsonl").open("x", encoding="utf8", newline="\n") as fp,
        ThreadPoolExecutor(workers) as pool,
    ):
        for i, row in enumerate(pool.map(lambda setting: render_key(banks, setting), schedule), 1):
            print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=fp, flush=True)
            if i % 20 == 0:
                print(i, len(schedule), flush=True)
    require(stamp == inputs(folder, spec, schedule)[1], "Changed inputs")
    ledger.write_new(
        out / "finish.json",
        {
            "seconds": time.monotonic() - start,
            "files": evidence(out),
            "time": ledger.timestamp(),
        },
    )


def evidence(out):
    return {n: ledger.digest(out / n) for n in ("start.json", "rows.jsonl")}


def validate(results, names):
    require(list(results) == list(names), "Unexpected model order")
    for k, r in results.items():
        data = np.array([r["attack"], r["body"]])
        require(
            data.shape == (2, 127) and np.isfinite(data).all() and np.isfinite(r["peak"]) and r["peak"] > 0,
            "Invalid levels",
        )
        require(
            len(bytes.fromhex(r["pcm"])) == 32
            and bool(r["changed"]) == (r["pcm"] != results["control"]["pcm"]),
            "Contradictory change flags",
        )
        require(
            r["changed"] == sorted(set(r["changed"]))
            and all(type(i) is int and 1 <= i <= 127 for i in r["changed"]),
            "Invalid commands",
        )
        if not r["changed"]:
            require(r == results["control"], f"Levels with identical PCM changed for {k}")


def replay(folder, out, spec, schedule):
    end = read(out / "finish.json")
    require(end["files"] == evidence(out), "Modified panel")
    initial = read(out / "start.json")
    require(initial["design"] == inputs(folder, spec, schedule)[1], "Changed schedule or methods")
    data = {}
    with (out / "rows.jsonl").open(encoding="utf8") as fp:
        for line, setting in zip(fp, schedule, strict=True):
            r = json.loads(line)
            require(r["setting"] == list(setting), "Changed input order")
            validate(r["results"], spec.NAMES)
            data[setting] = r["results"]
    return data, {"start": initial, "end": end}
