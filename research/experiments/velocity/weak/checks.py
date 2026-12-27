"""R44b. Factor separation and independent launch and waveform checks."""

import csv
from itertools import groupby, product

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from ..grid import require
from ..law import diagnostics, steps, sweeps
from . import abi, models, native

F = np.float32


def table(path):
    data = {}
    expected = set(product(sweeps.KEYS, (100,), (0,), range(1, 128)))
    expected.update(product(diagnostics.PROBE, steps.DYNAMICS, (127,), range(1, 128)))
    with path.open(encoding="ascii", newline="") as f:
        for r in csv.DictReader(f):
            key = tuple(int(r[k]) for k in ("key", "width", "soft", "velocity"))
            require(key not in data, "Repeated launch")
            data[key] = tuple(float(r[k]) for k in ("mapped", "speed", "stiffness", "power", "tint"))
    require(set(data) == expected, "Missing launch")
    return np.asarray([data[k] for k in sorted(data)], dtype=F)


def q2(k):
    m = F(11) - F(7.5) * ((F(k) - F(21)) / F(87))
    return F(2) * F(9.80665) * F(0.002) * (m + F(1.5)) / (m + F(1))


def controls(root):
    # CSV uses nine significant digits, enough to round-trip binary32 here.
    tables = {k: table(root / (k + ".csv")) for k in models.NAMES}
    ref = tables["control"]
    for k, v in tables.items():
        require(
            np.isfinite(v).all() and np.all(v[:, 1:3] > 0) and np.all(v[:, 3] > 1) and np.all(v[:, 4] > -1),
            "Invalid launch " + k,
        )
        require(np.array_equal(ref[:, (0, 3)], v[:, (0, 3)]), "Mapping or power changed")
    for a, b in (("shift", "edge"), ("curve", "joint")):
        require(np.array_equal(tables[a][:, :4], tables[b][:, :4]), "Static transmission coupled to mechanics")
    for a, b in (("control", "shift"), ("shift", "curve"), ("edge", "joint")):
        require(np.array_equal(tables[a][:, 4], tables[b][:, 4]), "Unexpected change in transmission")
    # Sort order above includes shifted probe rows between unshifted keys.
    keys = set(product(sweeps.KEYS, (100,), (0,), range(1, 128)))
    keys.update(product(diagnostics.PROBE, steps.DYNAMICS, (127,), range(1, 128)))
    mask = [s == 0 for k, w, s, v in sorted(keys)]
    values = {k: x[mask].reshape(88, 127, 5) for k, x in tables.items()}
    require(np.array_equal(values["control"], values["shift"]), "Shift changed unshifted launch")
    speed = values["control"][:, :, 1]
    p = values["control"][:, :, 3]
    beta = (p - F(1)) / (p + F(1))
    amp = F(6) * beta * beta
    q = np.asarray([q2(k) for k in sweeps.KEYS])[:, None]
    slack = np.maximum(F(0), F(1) - speed * speed / q)
    predicted = speed * np.sqrt(F(1) + amp * slack * slack)
    require(np.array_equal(predicted, values["curve"][:, :, 1]), "Unexpected quadratic velocity")
    require(
        np.all(np.diff(speed, axis=1) > 0) and np.all(amp < 3) and np.all(speed[:, 31:] * speed[:, 31:] >= q),
        "Invalid strong-strike boundary",
    )
    changed = {}
    for name, data in values.items():
        differ = np.any(data.view(np.uint32) != values["control"].view(np.uint32), axis=2)
        require(not differ[:, 31:].any(), "Unshifted launch changed from 32")
        changed[name] = {
            "settings": int(differ.sum()),
            "speeds": int((data[:, :, 1] != speed).sum()),
            "tints": int((data[:, :, 4] != values["control"][:, :, 4]).sum()),
        }
    return speed, {
        "counts": changed,
        "amplitude": [float(amp.min()), float(amp.max())],
        "min_derivative": float(1 - amp.max() / 3),
        "min_above_32": float((speed[:, 31:] ** 2 / q).min()),
    }


def masks(speeds, key, width):
    v = np.arange(1, 128, dtype=F)
    x = (v - F(64)) / F(63)
    u = v + (F(width) / F(100) - F(1)) * (v - F(64)) * (F(1) - x * x)
    require(np.all(np.diff(u) > 0) and u[0] == 1 and u[-1] == 127, "Invalid velocity map")
    slot = u.astype(int)
    a = speeds[key - 21, slot - 1]
    b = speeds[key - 21, np.minimum(slot, 126)]
    h = a + (b - a) * (u - slot.astype(F))
    return u < F(32), h * h < q2(key)


def verify_changes(data, speed):
    total = {k: 0 for k in models.NAMES}
    for (pedal, width, bright, key), rows in data.items():
        if pedal:
            continue
        edge, curve = masks(speed, key, width)
        legal = {
            "control": np.zeros(127, bool),
            "shift": np.zeros(127, bool),
            "edge": edge,
            "curve": curve,
            "joint": edge | curve,
        }
        for k, r in rows.items():
            allowed = legal[k]
            if bright == width == 100:
                require(not allowed[31:].any(), "Nominal invariance missing")
            require(all(allowed[v - 1] for v in r["changed"]), f"Unexpected PCM change in {k} at {key}/{width}")
            total[k] += int((~allowed).sum())
    return total


def describe(root, reference):
    results, meta = native.read(root)
    data, panel = abi.read(root)
    count = native.originals(root, results, reference)
    samples = abi.originals(data, reference)
    speed, launch = controls(root / "native")
    fixed = verify_changes(data, speed)
    flags = {k: [] for k in models.NAMES}
    for k, p in meta["probes"].items():
        if any(r["nonpositive"] or r["minimum"] <= 0 for r in p["launch"]["checks"]):
            flags[k].append("speed")
    for s, r in results.items():
        if not r[-1]["pass"]:
            flags[s[-1]].append(list(s[:3]))
    groups = []
    for setting, g in groupby(data, key=lambda s: s[:3]):
        soft, width, bright = setting
        points = list(g)
        keys = [case[-1] for case in points]
        reports = {}
        for name in models.NAMES:
            cells = [data[case][name] for case in points]
            levels = np.array([[v["attack"], v["body"]] for v in cells])
            record = diagnostics.view(keys, width, levels)
            record.update(
                peak=max(v["peak"] for v in cells),
                changed=sum(len(v["changed"]) for v in cells),
                hashes=canonical([v["pcm"] for v in cells]),
            )
            if not soft and bright == 100:
                diagnostics.compare_steps(keys, levels, results[steps.PRIMARY, 0, width, name])
            if any(record["flags"].values()) or record["peak"] > 0.991:
                flags[name].append([steps.PRIMARY, *setting])
            reports[name] = record
        groups.append({"setting": list(setting), "keys": keys, "measurements": reports})
    require(len(groups) == 9 and len(results) == 75, "Missing grid groups")
    return {
        "scripts": {m.__name__: ledger.digest(m.__file__) for m in (native, abi, diagnostics)},
        "method": ledger.digest(__file__),
        "control_cases": count,
        "control_sweeps": samples,
        "launch": launch,
        "invariant_strikes": fixed,
        "dynamics": meta,
        "panel": panel,
        "flags": flags,
        "conditions": [{"setting": list(x), "values": v} for x, v in results.items()],
        "groups": groups,
    }
