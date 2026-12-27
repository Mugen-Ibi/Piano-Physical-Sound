"""Summarize the frozen R60a capture; never replay the score or select a new model."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.framework import provenance as p
from research.framework.native import Library

from . import trace
from .model import SUITE
from .run import CONDITIONS, EVENT_HASH, RATE, hash_array, require


def read(path):
    return json.loads(path.read_bytes())


def power(x):
    return np.mean(np.square(x, dtype=np.float64))


def db(v):
    return float(10 * np.log10(max(v, 1.0e-40)))


def contact(x, t):
    hit = x[t : t + RATE // 20].astype(float)
    f = hit[:, trace.FORCE]
    require(np.any(f > 0) and min(f) >= 0, "Expected hammer contact")
    mass = hit[0, trace.MASS]
    v = hit[0, trace.SPEED] + f[0] / (mass * RATE)
    return {
        "delay_frames": int(np.argmax(f > 0)),
        "impulse_Ns": float(f.sum() / RATE),
        "hammer_loss_J": float(0.5 * mass * (v * v - hit[-1, trace.SPEED] ** 2)),
    }


def measure(lib, folder, c, r):
    w = c["window"]
    keys = w["keys"]
    signals = {n: np.load(folder / (n + ".npy"), allow_pickle=False) for n in ("courses", "signal", "mix")}
    y = signals["signal"]
    mix = signals["mix"]
    tracks = signals["courses"]
    require(
        [hash_array(x) for x in tracks] == r["courses"]
        and hash_array(mix) == r["mix"]
        and hash_array(y) == r["signal"],
        "Changed capture",
    )
    t = c["next_key"] - w["start"]
    b = tracks[0]
    hit = contact(tracks[-1] if c["name"] == "weak" else b, t)
    windows = []
    for u, k in zip(c["attacks"], keys[-len(c["attacks"]) :], strict=True):
        j = u - w["start"]
        size = RATE // 25
        # Full stored history of this input (>=5 s before the test).
        part = trace.project(lib, k, tracks[keys.index(k)])
        pair = []
        for a in (j - size, j):
            stop = a + size
            layer = part[a:stop].astype(float)
            total = mix[a:stop, trace.BEFORE].astype(float)
            rest = total - layer
            cross = 2 * np.mean(layer * rest)
            require(abs(power(total) - power(layer) - power(rest) - cross) < 1e-12, "Pressure identity")
            pair.append({"full": power(total), "key": power(layer), "rest": power(rest), "cross": cross})
        before, after = pair
        windows.append(
            {"key": k, "before": before, "after": after, "ratio_db": db(after["key"] / after["rest"])}
        )
    return {
        "case": c["name"],
        "condition": r["intervention"],
        "sha256": r["signal"],
        "prefix": r["identical_frames"],
        "f1_db": db(power(b[t - 1, trace.FUND])),
        "rail": float(mix[t - 1, trace.RAIL]),
        "hit": hit,
        "targets": windows,
        "limited": int(np.count_nonzero(np.any(y != mix[:, trace.BEFORE], axis=1))),
    }


def archive(root, out):
    src = read(root / "manifest.json")
    end = read(root / "end.json")
    require(src["events"] == EVENT_HASH and end["manifest"] == p.digest(root / "manifest.json"), "Mismatch")
    dll, info = SUITE.inspect(root.parent / "a1/engines", "capture")
    require(info["engine"] == src["engine"]["capture"]["engine"], "Projector binary")
    lib = Library(dll)
    rows = [
        {
            "study": src["study"],
            "version": src["source"]["checkout"],
            "runtime": info["engine"],
            "run": end["manifest"],
            "end": p.digest(root / "end.json"),
            "cases": src["cases"],
            "control": read(root / "control.json"),
            "tests": read(root / "synthetic.json"),
        }
    ]
    for c in src["cases"]:
        name = c["name"]
        group = end["results"][name]
        require(set(group) == set(CONDITIONS) - ({"both"} if name == "weak" else set()), "Missing comparison")
        for n in CONDITIONS:
            if n not in group:
                continue
            folder = root / name / n
            require(group[n] == read(folder / "record.json"), "Row identity")
            row = measure(lib, folder, c, group[n])
            if n == "baseline":
                base = row
            delta = [
                x["ratio_db"] - b["ratio_db"] for x, b in zip(row["targets"], base["targets"], strict=True)
            ]
            row.update(f1_delta_db=row["f1_db"] - base["f1_db"], median_delta_db=float(np.median(delta)))
            rows.append(row)
            print(
                name,
                n,
                *(round(row[k], 4) for k in ("f1_delta_db", "median_delta_db")),
                row["limited"],
                flush=True,
            )
    with out.open("x", encoding="utf8", newline="\n") as f:
        for row in rows:
            print(json.dumps(row, separators=(",", ":"), allow_nan=False), file=f)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    archive(args.input, args.output)
