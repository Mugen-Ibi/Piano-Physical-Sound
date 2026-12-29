"""R41p. Summarize timing shifts and force differences at matched intervened blows."""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import numpy as np

from . import observe as o

HOSTS = ("win", "linux")
WIDTHS = ("sse2", "avx2")
require = o.require
DT = 1.0 / 48000
STRIDE = 257


def change(a, b):
    return None if a <= 0 or b <= 0 else 10 * math.log10(b / a)


def compare(x, y):
    require(x.shape == y.shape and np.isfinite(x).all() and np.isfinite(y).all(), "invalid paired data")
    x, y = x.astype(float), y.astype(float)
    diff = x - y
    a = float(np.sum(x * x))
    b = float(np.sum(y * y))
    err = float(np.sum(diff * diff))
    scale = (a + b) / 2.0
    return {
        "count": x.size,
        "ss": [a, b],
        "error": err,
        "relative": None if scale == 0 else err / scale,
        "max": float(np.max(abs(diff))) if x.size else None,
    }


def describe(force):
    require(force.shape == (STRIDE,) and (force >= 0.0).all() and np.isfinite(force).all(), "invalid force")
    on = np.flatnonzero(force)
    return {
        "first": int(on[0]) if on.size else None,
        "last": int(on[-1]) if on.size else None,
        "contact": int(on.size),
        "impulse_Ns": DT * float(np.sum(force, dtype=float)),
        "ms_N2": float(np.mean(force.astype(float) ** 2)),
        "maximum_N": float(np.max(force)),
    }


def snapshot(folder, key, hit, which):
    records = np.memmap(folder / "observed.bin", "<f4", "r", shape=o.CHANNELS)
    row = records[which, :, o.KEYS.index(key), :]
    force = row[:, 7].copy()
    i = (hit - 1) * STRIDE
    head = row[i, :10].astype(float).tolist()
    y = o.audio((folder / "abi.bin").read_bytes())[1][which].copy()
    return force, y, head


def effect(control, trial):
    out = {"control": control, "trial": trial}
    out["delta_db"] = change(control["error"], trial["error"])
    a, b = control["relative"], trial["relative"]
    out["normalized_delta_db"] = None if a is None or b is None else change(a, b)
    return out


def contrast(folder, label, spec, which):
    key, hit, gap = spec
    i = (hit - 1) * STRIDE
    end = i + STRIDE
    control = {host: snapshot(folder / host / "control", key, hit, which) for host in HOSTS}
    test = {host: snapshot(folder / host / label, key, hit, which) for host in HOSTS}
    regions = {
        "force": (0, slice(i, end)),
        "later_hits": (0, slice(end, o.ACTIVE)),
        "release_force": (0, slice(o.ACTIVE, None)),
        "pcm": (1, slice(i, end)),
        "pcm_to_end": (1, slice(i, None)),
    }
    cross = {}
    within = {host: {} for host in HOSTS}
    for name, (column, s) in regions.items():
        a, b = [compare(values["win"][column][s], values["linux"][column][s]) for values in (control, test)]
        cross[name] = effect(a, b)
        for host in HOSTS:
            within[host][name] = compare(control[host][column][s], test[host][column][s])
    for host, item in within.items():
        old, new = (describe(v[host][0][i:end]) for v in (control, test))
        item["baseline"] = old
        item["placed"] = new
        item["first_shift"] = (
            None if old["first"] is None or new["first"] is None else new["first"] - old["first"]
        )
        item["head"] = [control[host][2], test[host][2]]
        if not gap:
            require(all(item[n]["error"] == 0 for n in regions), "sham mismatch")
    return {"key": key, "hit": hit, "microns": gap, "cross": cross, "within": within}


def analyze(folder, verify):
    stamp = {host: o.drive(folder / host, host, True) for host in HOSTS}
    states = {
        host: {name: entry["state"] for name, entry in record["cases"].items() if entry["state"]}
        for host, record in stamp.items()
    }
    details = {}
    for w, width in enumerate(WIDTHS):
        details[width] = {
            label: contrast(folder, label, spec, w) for label, spec in o.cases() if label != "control"
        }
    main = []
    for hit in o.HITS:
        row = details["avx2"][f"k53-n{hit}-g100"]
        main.append(
            {
                "hit": hit,
                "force": row["cross"]["force"],
                "first": {
                    k: [item[step]["first"] for step in ("baseline", "placed")]
                    for k, item in row["within"].items()
                },
            }
        )
    record = {
        "id": "R41p",
        "identity": o.sources(),
        "files": {
            host: {
                name: o.p.digest(folder / host / name)
                for name in ("built.json", "record.json", "cases.json", "end.json")
            }
            for host in HOSTS
        },
        "state_changes": states,
        "hold_state": any(states.values()),
        "main": main,
        "widths": details,
    }
    out = folder / "summary.json"
    if not verify:
        o.p.write_new(out, record)
    require(record == o.read(out), "different result")
    for row in main:
        print(row["hit"], row["force"]["delta_db"], row["force"]["normalized_delta_db"], row["first"])
    print("state warnings", record["hold_state"], o.p.digest(out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify", action="store_true")
    opts = parser.parse_args()
    analyze(opts.directory.resolve(), opts.verify)
