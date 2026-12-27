"""A10g. Exact reset, pedal-only prelude, entry and tail tests through the C ABI."""

import argparse
import time
from dataclasses import replace
from hashlib import sha256
from itertools import cycle, product
from pathlib import Path

import numpy as np

from research.experiments import partition, prefix, prefix_suite
from research.framework import provenance as ledger
from research.framework.native import MAX_FRAMES, Engine, Event, Library

from . import models

PATTERNS = {"single": (1 << 20,), "uneven": (63, 1, 9, 192, 13, 17, 127, 128, 512), "one": (1,)}
RATES = (44100, 44101, 48000, 88200, 95999, 96000)


def jobs(rate):
    cc, on, off = Event.cc, Event.on, Event.off
    first = rate // 9 + 37
    return {
        "silence": (first, []),
        "pedal": (first, [cc(0, 64, 127), cc(511, 66, 127), cc(933, 64, 54), cc(1356, 121, 0)]),
        "shift": (
            first + 4096,
            [
                cc(19, 64, 127),
                cc(508, 67, 76),
                cc(first, 66, 127),
                on(first, 21, 78),
                on(first, 88, 12),
                on(first, 108, 124),
                off(first + 203, 21),
                cc(first + 557, 123, 0),
                cc(first + 1307, 64, 0),
            ],
        ),
        "release": (
            first + 8192,
            [
                on(0, 81, 0),
                off(5, 90),
                cc(78, 123, 0),
                on(first, 45, 96),
                cc(first, 66, 127),
                off(first + 83, 45),
                cc(first + 321, 66, 0),
                cc(first + 656, 123, 0),
                on(first + 1103, 45, 32),
            ],
        ),
        "flush": (
            first + 8192,
            [
                on(0, 101, 126),
                on(0, 32, 70),
                cc(1, 64, 87),
                cc(409, 120, 0),
                cc(409, 66, 127),
                cc(799, 64, 127),
                cc(863, 67, 85),
                on(first, 30, 44),
                cc(first + 829, 64, 12),
                off(first + 901, 30),
            ],
        ),
        "zero-gap": (
            2049,
            [on(0, 97, 127), cc(63, 120, 0), on(63, 26, 99), cc(1088, 120, 0), on(1089, 89, 90), off(1090, 89)],
        ),
        "trim": (
            2049,
            [
                on(0, 97, 127),
                cc(123, 120, 0),
                Event.parameter(127, "resonance", 2),
                Event.parameter(356, "room", 0),
                cc(433, 64, 121),
                on(1025, 63, 90),
            ],
        ),
        "same-rate": (1283, [cc(7, 64, 48), on(65, 91, 52), off(281, 91)]),
        "other-rate": (1283, [cc(0, 64, 127), cc(11, 121, 0), on(89, 21, 127), off(277, 21)]),
    }


def run_job(engine, rate, name, pattern):
    length, actions = jobs(rate)[name]
    # Leave a nonzero bridge field and ringing pedal in the same instance.
    engine.set_parameters(resonance=1, room=1)
    engine.reset()
    engine.render(160, [Event.on(0, 102, 126), Event.on(0, 46, 99), Event.cc(9, 64, 127)])
    if name == "same-rate":
        engine.set_sample_rate(rate)
    elif name == "other-rate":
        engine.set_sample_rate(44100 if rate != 44100 else 96000)
        engine.set_sample_rate(rate)
    else:
        engine.reset()
    out = np.full((length, 2), np.nan, dtype=np.float32)
    start = cursor = 0
    for n in cycle(pattern):
        end = min(length, start + n)
        events = []
        while cursor < len(actions) and actions[cursor].frame < end:
            event = actions[cursor]
            events.append(replace(event, frame=event.frame - start))
            cursor += 1
        engine.process_into(out[start:end], events)
        start = end
        if end == length:
            break
    state = engine.state()
    if (
        cursor != len(actions)
        or not np.isfinite(out).all()
        or state["frames"] != length
        or state["events"] != len(actions)
        or state["sample_rate"] != rate
    ):
        raise ValueError("Incomplete event stream")
    if (name == "silence") == bool(np.any(out)):
        raise ValueError("Unexpected silence or nonzero rest state")
    return out, state, engine.parameters()


def probe(src, variant, parent):
    reference, new = [Library(models.verify(src, name)) for name in (parent, variant)]
    diffs, hashes = {}, {}
    total = 0
    for rate, backend in product(RATES, prefix.BACKENDS):
        with Engine(reference, rate, backend) as ref, Engine(new, rate, backend) as alt:
            for name, (length, _) in jobs(rate).items():
                for label, pattern in PATTERNS.items():
                    if label == "one" and length > 2049:
                        continue
                    if not pattern or not all(0 < p <= MAX_FRAMES for p in pattern):
                        raise ValueError("Invalid pattern")
                    key = f"{rate}-{backend}-{name}-{label}"
                    a, state, params = run_job(ref, rate, name, pattern)
                    b, other, setting = run_job(alt, rate, name, pattern)
                    total += length
                    delta = partition.difference(a, b)
                    hashes[key] = sha256(a).hexdigest()
                    if delta["count"] or state != other or params != setting:
                        diffs[key] = {
                            "pcm": delta,
                            "before": state,
                            "after": other,
                            "parameters": [params, setting],
                            "sha256": sha256(b).hexdigest(),
                        }
        print(parent, rate, backend, len(hashes), len(diffs), flush=True)
    return {
        "parent": parent,
        "variant": variant,
        "version": reference.version_text,
        "frames": total,
        "cases": len(hashes),
        "changed": diffs,
        "expected": hashes,
    }


def run(root):
    models_dir = root / "engines"
    dest = root / "prelude"
    dest.mkdir()
    start, tick = ledger.timestamp(), time.monotonic()
    controls = {}
    for name in [*models.IDLE.values(), *models.IDLE]:
        binary = models.verify(models_dir, name)
        data = prefix.run(binary)
        prefix_suite.check(data)
        controls[name] = data
        ledger.write_new(dest / (name + ".json"), data)

    results = {}
    for name, parent in models.IDLE.items():
        workload = probe(models_dir, name, parent)
        ledger.write_new(dest / (name + "-jobs.json"), workload)
        results[name] = {k: v for k, v in workload.items() if k != "expected"}
        results[name]["prefix"] = prefix_suite.compare(controls[parent], controls[name])
    inputs = {p.name: ledger.digest(p) for p in dest.iterdir() if p.is_file()}
    for name, record in controls.items():
        if ledger.digest(models.verify(models_dir, name)) != record["binary"]["sha256"]:
            raise ValueError("Changed binary")
    out = {
        "id": "A10g",
        "schema": 1,
        "started": start,
        "seconds": time.monotonic() - tick,
        "results": results,
        "environment": ledger.environment(),
        "script": ledger.digest(__file__),
        "models": ledger.digest(models.__file__),
        "binaries": {k: v["binary"]["sha256"] for k, v in controls.items()},
        "evidence": inputs,
    }
    ledger.write_new(dest / "summary.json", out)
    if any(r["changed"] or any(r["prefix"].values()) for r in results.values()):
        raise ValueError("Different output")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    run(p.parse_args().root)
