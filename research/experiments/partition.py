"""A10b. Verify bitwise buffer invariance through the public C ABI."""
import argparse
from hashlib import sha256
from itertools import cycle
import json
from pathlib import Path
import time

import numpy as np

from research.framework import provenance as ledger
from research.framework.native import Engine, Event, Library, MAX_FRAMES

MATRIX = ledger.ROOT/"research/measurements/architecture/partition-inputs.json"
PARAMS = {1: "gain", 3: "resonance", 4: "room"}
BACKENDS = {1: "sse2", 2: "avx2"}


def render(engine, job, pattern):
    frames, actions, controls = job
    if (not frames or not pattern or any(not 0 < p <= MAX_FRAMES for p in pattern)
            or any(e[0] < 0 or e[0] >= frames for e in actions)
            or actions != sorted(actions, key=lambda e: e[0])
            or set(controls)-{str(i) for i in PARAMS}):
        raise ValueError("Invalid job")
    engine.set_parameters(**{name: controls.get(str(i), 1.) for i, name in PARAMS.items()})
    engine.reset()
    out = np.full((frames, 2), np.nan, dtype=np.float32)
    offset = index = 0
    for requested in cycle(pattern):
        end = min(frames, offset+requested)
        events = []
        while index < len(actions) and actions[index][0] < end:
            at, kind, number, value = actions[index]
            events.append(Event(at-offset, kind, number, value))
            index += 1
        engine.process_into(out[offset:end], events)
        offset = end
        if end == frames:
            break
    if index != len(actions) or not np.isfinite(out).all():
        raise ValueError("Failed to render a complete finite signal")
    return out


def difference(reference, observed):
    if reference.shape != observed.shape or reference.dtype != np.float32 or observed.dtype != np.float32:
        raise ValueError("Input shape or encoding differs")
    changed = np.flatnonzero(reference.view(np.uint32) != observed.view(np.uint32))
    if not len(changed):
        return dict(count=0, peak=0., rms=0.)
    delta = reference.astype(np.float64)-observed
    return dict(count=int(len(changed)), peak=float(np.max(abs(delta))), first=int(changed[0]//2),
                last=int(changed[-1]//2), rms=float(np.sqrt(np.mean(delta**2))))


def run(binary, *, match=None, extended=False):
    start = ledger.timestamp()
    clock = time.monotonic()
    data = json.loads(MATRIX.read_bytes())
    design, rows = data["design"], {}
    library = Library(binary)
    fingerprint = ledger.build_identity(binary)
    parts = design["partitions"]
    if extended:
        parts.update(tiny=[1, 7, 8, 9, 13, 23, 32, 47, 65, 113, 192, 256],
                     boundary=[63, 1, 65, 62, 2, 5, 1, 127, 256, 257])
    mismatch = []
    for rate, jobs in design["inputs"].items():
        for width, mode in BACKENDS.items():
            with Engine(library, int(rate), mode) as engine:
                for label, job in jobs.items():
                    k = f"{rate}-{width}-{label}"
                    truth = render(engine, job, parts["full"])
                    digest = sha256(truth.tobytes()).hexdigest()
                    if match and digest != data["hashes"][match][k]:
                        mismatch.append(k)
                    checks = {part: difference(truth, render(engine, job, pat))
                              for part, pat in parts.items() if part != "full"}
                    rows[k] = dict(sha256=digest, frames=len(truth), checks=checks)
            print(rate, mode, len(rows), flush=True)
    if ledger.digest(binary) != fingerprint["sha256"] or set(rows) != set(data["hashes"]["clock36"]):
        raise ValueError("Input or binary changed")
    all_checks = [j for r in rows.values() for j in r["checks"].values()]
    return dict(experiment="A10b", schema=1, started=start, seconds=time.monotonic()-clock,
                binary=fingerprint, version=library.version_text, matrix=ledger.digest(MATRIX),
                script=ledger.digest(__file__), match=match, mismatched=mismatch, extended=extended,
                parts=parts, comparisons=len(all_checks), unequal=sum(j["count"] > 0 for j in all_checks),
                max_difference=max(j["peak"] for j in all_checks), records=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--match", choices=["clock36"])
    p.add_argument("--extended", action="store_true")
    p.add_argument("--expect-exact", action="store_true")
    a = p.parse_args()
    result = run(a.binary, match=a.match, extended=a.extended)
    ledger.write_new(a.out, result)
    print(result["unequal"], "of", result["comparisons"], "peak", result["max_difference"],
          "different controls", len(result["mismatched"]))
    if (a.expect_exact and result["unequal"]) or result["mismatched"]:
        raise SystemExit(1)
