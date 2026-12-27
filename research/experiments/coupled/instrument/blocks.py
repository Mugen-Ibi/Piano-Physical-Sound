"""R38c. Public ABI rendering with parameter endpoints and in-contact restrikes."""
import argparse
import hashlib
from pathlib import Path
import time

import numpy as np

from research.experiments.partition import difference
from research.framework import provenance as ledger
from research.framework.native import Library, Engine, Event
from research.framework.render import schedule
from . import variants

PARTS = (1, 7, 32, 64, 128, 192, 256, 512, 1024)
KEYS = (21, 31, 44, 60, 76, 84, 93, 108)
RATES = (44100, 48000, 88200, 96000)


def scenario(limits, rate, which):
    frames = rate // 14
    opt = {k: v[2] for k, v in limits.items()}
    if which < 2:
        opt.update({k: v[which] for k, v in limits.items() if k != "gain"})
    events = [Event.cc(0, 64, 63), Event.cc(0, 67, 127)]
    for i, k in enumerate(KEYS):
        events.append(Event.on(1 + i, k, 127 if i % 2 else 1))
    for j, t in enumerate((rate//400+1, rate//75-1, rate//32+17)):
        events += [Event.cc(t, 67, (0, 64, 127)[j]), Event.cc(t, 64, (127, 0, 72)[j]),
                   Event.parameter(t, "brightness", limits["brightness"][j%2])]
        for i, k in enumerate(KEYS):
            events += [Event.off(t-2, k), Event.on(t+2+i, k, 127 if (i+j)%2 == 0 else 22)]
    events.extend(Event.off(frames-173, k) for k in KEYS)
    events.extend((Event.parameter(frames-61, "gain", limits["gain"][1]),
                   Event.parameter(frames-3, "gain", limits["gain"][0])))
    return frames, opt, sorted(events, key=lambda e:e.frame)


def run(engine, case, length):
    frames, opt, events = case
    engine.set_parameters(**opt)
    engine.reset()
    audio = schedule(engine, frames, events, chunk=length)
    if (not np.isfinite(audio).all() or not 0 < abs(audio).max() <= 1.
            or engine.state()["events"] != len(events)):
        raise ValueError("Invalid block, events, or audio")
    return audio


def measure(path):
    library = Library(path)
    data = []
    start = time.monotonic()
    binary = ledger.build_identity(path)
    for width in ("sse2", "avx2"):
        # R38a/c use an internal 192 kHz convergence reference. The
        # production API must reject the same rate on both backends.
        try:
            with Engine(library, 192000, width):
                raise AssertionError("Unsupported production rate accepted")
        except ValueError as exc:
            if "44100..96000" not in str(exc):
                raise
        for rate in RATES:
            with Engine(library, rate, width) as e:
                for idx in range(3):
                    case = scenario(library.controls, rate, idx)
                    full = run(e, case, case[0])
                    checks = [difference(full, run(e, case, chunk)) for chunk in PARTS]
                    data.append(dict(rate=rate, backend=width, param=idx, frames=len(full),
                                     sha=hashlib.sha256(full.tobytes()).hexdigest(),
                                     peak=float(abs(full).max()), split=checks))
    if ledger.digest(path) != binary["sha256"]:
        raise ValueError("Engine changed")
    return dict(engine=binary, rejected_192k=True, controls=library.controls, data=data, seconds=time.monotonic()-start,
                comparisons=len(data)*len(PARTS), failures=sum(t["count"] > 0 for r in data for t in r["split"]))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    a = p.parse_args()
    result = dict(study="R38c", time=ledger.timestamp(), script=ledger.digest(__file__), parts=PARTS,
                  environment=ledger.environment(), results={})
    for label in variants.MODELS:
        path = variants.verify(a.folder, label)
        x = result["results"][label] = measure(path)
        print(label, x["comparisons"], x["failures"], flush=True)
    ledger.write_new(a.target, result)
