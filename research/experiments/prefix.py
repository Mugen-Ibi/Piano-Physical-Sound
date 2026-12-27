"""A10e. Does a longer render change frames strictly before first rail lift?"""

import argparse
import time
from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np

from research.experiments import partition
from research.framework import native
from research.framework import provenance as ledger

RATES = (44100, 48000, 88200, 96000)
BACKENDS = ("sse2", "avx2")
SECONDS = (2, 7)
TAIL = 128
LIFT = float(np.float32(0.12))
CHECKS = ("cut_prefix", "cut_suffix", "packet_prefix", "packet_suffix", "cut_vs_packet")


def first_lift(engine):
    """Offset 0 means the first CC64 sample itself lifts the damper."""
    engine.reset()
    before = engine.state()["rail"]
    if before != 0:
        raise ValueError("Expected rail at rest on reset")
    for offset in range(4096):
        events = [native.Event.cc(0, 64, 127)] if offset == 0 else []
        pcm = engine.render(1, events)
        after = engine.state()["rail"]
        if not np.isfinite(pcm).all() or not before <= after <= 1.0:
            raise ValueError("Invalid damper rise")
        if after > LIFT:
            return {"offset": offset, "before": before, "after": after, "phase": offset % 64}
        before = after
    raise ValueError("Damper did not lift")


def render(engine, length, actions, cut=None):
    engine.reset()
    signal = np.full((length, 2), np.nan, dtype=np.float32)
    if cut is not None:
        if not 0 < cut < length:
            raise ValueError("Cut must be inside signal")
        engine.process_into(signal[:cut], [e for e in actions if e.frame < cut])
        local = [replace(e, frame=e.frame - cut) for e in actions if e.frame >= cut]
        engine.process_into(signal[cut:], local)
    else:
        engine.process_into(signal, actions)
    state = engine.state()
    if not np.isfinite(signal).all() or state["frames"] != length or state["events"] != len(actions):
        raise ValueError("Incomplete or nonfinite signal")
    return signal


def comparisons(reference, split, packet, cut):
    if not (reference.shape == split.shape == packet.shape == (len(reference), 2) and 0 < cut < len(reference)):
        raise ValueError("Expected identical stereo layout and a valid cut")

    def suffix(other):
        result = partition.difference(reference[cut:], other[cut:])
        if result["count"]:
            for k in ("first", "last"):
                result[k] += cut
        return result

    return {
        "cut_prefix": partition.difference(reference[:cut], split[:cut]),
        "cut_suffix": suffix(split),
        "packet_prefix": partition.difference(reference[:cut], packet[:cut]),
        "packet_suffix": suffix(packet),
        "cut_vs_packet": partition.difference(split, packet),
    }


def probe(engine, t, offset, strike, cc):
    cut = t + offset
    events = [native.Event.on(0, 60, 80), native.Event.off(2600, 60)] if strike else []
    events.append(native.Event.cc(t, 64, cc))
    packet = events + [native.Event.cc(cut, 67, 0)]
    full = render(engine, cut + TAIL, events)
    split = render(engine, cut + TAIL, events, cut)
    extra = render(engine, cut + TAIL, packet)
    checks = comparisons(full, split, extra, cut)
    return {
        "t": t,
        "before_cc": any(row.get("first", t) < t for row in checks.values()),
        "strike": strike,
        "cc64": cc,
        "cut": cut,
        "frames": len(full),
        "sha256": [sha256(signal).hexdigest() for signal in (full, split, extra)],
        "checks": checks,
    }


def summarize(records):
    def group(rows):
        out = {"cases": len(rows)}
        for key in CHECKS:
            checks = [row["checks"][key] for row in rows]
            out[key] = {
                "changed": sum(c["count"] > 0 for c in checks),
                "floats": sum(c["count"] for c in checks),
                "peak": max(c["peak"] for c in checks),
                "rms_max": max(c["rms"] for c in checks),
            }
        return out

    return {
        f"{'strike' if strike else 'silent'}-{cc}": group(
            [row for row in records.values() if row["strike"] == strike and row["cc64"] == cc]
        )
        for strike, cc in product((False, True), (0, 127))
    }


def run(binary):
    start, tick = ledger.timestamp(), time.monotonic()
    binary = Path(binary)
    fingerprint = ledger.build_identity(binary)
    lib = native.Library(binary)
    levels, results = {}, {}
    for rate, mode in product(RATES, BACKENDS):
        prefix = f"{rate}-{mode}"
        with native.Engine(lib, rate, mode) as engine:
            state = engine.state()
            if state["backend"] != mode or state["sample_rate"] != rate:
                raise ValueError("Backend or rate mismatch")
            lift = levels[prefix] = first_lift(engine)
            for seconds, strike, cc in product(SECONDS, (False, True), (0, 127)):
                key = f"{prefix}-{seconds}-{int(strike)}-{cc}"
                results[key] = probe(engine, rate * seconds, lift["offset"], strike, cc)
        print(prefix, lift["offset"], len(results), flush=True)
    if fingerprint["sha256"] != ledger.digest(binary) or len(results) != 64:
        raise ValueError("Binary changed or incomplete run")
    return {
        "experiment": "A10e",
        "schema": 1,
        "started": start,
        "seconds": time.monotonic() - tick,
        "environment": ledger.environment(),
        "control": "full",
        "hashes": ["full", "split", "packet"],
        "binary": fingerprint,
        "version": lib.version_text,
        "inputs": {
            p.name: ledger.digest(p)
            for p in map(Path, (__file__, partition.__file__, native.__file__, ledger.__file__))
        },
        "threshold": LIFT,
        "levels": levels,
        "summary": summarize(results),
        "records": results,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--expect-exact", action="store_true")
    a = p.parse_args()
    if a.out.exists():
        p.error("Choose an unused output")
    result = run(a.binary)
    ledger.write_new(a.out, result)
    print({k: [v[c]["changed"] for c in CHECKS] for k, v in result["summary"].items()})
    if a.expect_exact and any(v[c]["changed"] for v in result["summary"].values() for c in CHECKS):
        raise SystemExit(1)
