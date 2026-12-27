"""R50. Reuse the two published key-release probes without changing their estimators."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly, sosfiltfilt

from research.experiments.low50 import probe as low
from research.experiments.stop48 import curve
from research.experiments.strike48 import listen as l

h, p, require = l.h, l.p, l.require
BANDS = ((30, 75), (90, 111), (125, 155), (170, 220))
SCALARS = ("peak", "rise", "peak_ms", "low_held", "main_drop", "broad_drop", "high_attack", "on_corr", "corr")
OTHER = ("view", "band30", "band90", "band125", "band170", "clock")
SIGNALS = ("P_S0_M54", "P_S0_M69")


def listening(x, performance, offset):
    norm = resample_poly(x, 1, 6, axis=0)
    view = sosfiltfilt(low.LOW, norm, axis=0)
    origin = performance.notes[0][0] * 1000 - 40 + offset
    for note in performance.notes[:2]:
        ms = note[1] * 1000 - origin
        energy = low.spectrum(low.clip(norm, ms))
        yield dict(
            view=low.db(low.clip(view, ms)),
            clock=int(np.argmax([low.db(low.clip(view, ms + j, -20, 20)) for j in range(0, 181, 5)])) * 5,
            **{f"band{a}": low.band(energy, a, b)[1] for a, b in BANDS},
        )


def evaluate(folder, row):
    # R48c's historical entry point takes its source from a module-level path.
    # Do not run this block concurrently inside a process.
    previous = curve.ROOT
    try:
        curve.ROOT = folder
        records = list(curve.metrics(list(curve.measures(row))))
    finally:
        curve.ROOT = previous
    require(len(records) == 4, "Incomplete measurements")
    performance, _, _ = h.performance(row)
    for i, x in enumerate(l.pair(folder, row, "first")):
        source = ("real", "model")[i]
        group = [a for a in records if a["src"] == source]
        signals = list(listening(x, performance, row["offsets_ms"][i]))
        require([v["n"] for v in group] == [1, 2], "Strike order")
        yield (
            {k: [float(v[k]) for v in group] for k in SCALARS} | {k: [v[k] for v in signals] for k in OTHER},
            group,
        )


def build(folder, parent, cases, expected):
    rows = [r for r in l.sources(folder) if r["style"] == "RE"]
    require(len(rows) == 28 and len({r["id"] for r in rows}) == 28, "Incomplete panel")
    for row in rows:
        name = l.name(row)
        require(
            all(row[k] == parent[name][k] for k in ("real", "midi", "keys", "velocities", "pedal")),
            "Changed inputs",
        )
        data = cases.setdefault(
            name, {"midi": row["keys"][0], "pedal": row["pedal"], "flags": parent[name]["flags"]}
        )
        (ref, real), (model, synth) = evaluate(folder, row)
        require(data.setdefault("real", ref) == ref, "Different reference")
        require(folder.name not in data, "Duplicate or reserved model name")
        data[folder.name] = model
        for v in real + (synth if folder.name == "control" else []):
            a = expected[name, v["src"], v["n"]]
            require(all(float(a[k]) == v[k] for k in SCALARS), "Original R48c measurement drift")


def absolutes(d, label):
    return {k: np.abs(np.subtract(d[label][k], v)).mean() for k, v in d["real"].items()}


def run(root, labels):
    require(labels[0] == "control" and len(set(labels)) == len(labels) and "real" not in labels, "Labels")
    parent, _ = l.split(l.sources(low.ROOT))
    csv_path = curve.OUT / "metrics.csv"
    with csv_path.open(encoding="utf8", newline="") as f:
        expected = {(r["name"], r["src"], int(r["n"])): r for r in csv.DictReader(f)}
    require(len(expected) == 112, "Reference subset")
    meta = {
        "measure": {
            str(Path(f).resolve().relative_to(p.ROOT).as_posix()): p.digest(f)
            for f in (__file__, low.__file__, curve.__file__, l.__file__, csv_path)
        },
        "runs": {},
    }
    cases = {}
    for name in labels:
        build(root / name, parent, cases, expected)
        meta["runs"][name] = p.digest(root / name / "done.json")
        print(
            name,
            *(
                tuple(
                    round(float(absolutes(cases[v], name)[field]), 2)
                    for field in ("peak", "rise", "peak_ms", "view", "clock")
                )
                for v in SIGNALS
            ),
            flush=True,
        )
    # The first experiment had a treatment literally named "key".
    # Keep the old output as evidence and compare every signal field.
    legacy = root / "returns.json"
    if legacy.exists():
        old = json.loads(legacy.read_bytes())
        require(old["meta"]["runs"] == meta["runs"] and set(old["cases"]) == set(cases), "Wrong archive")
        for name, row in cases.items():
            before = old["cases"][name]
            expected_key = int(name.rsplit("_M", 1)[1])
            require(row["midi"] == expected_key, "Inconsistent MIDI key")
            require(dict(before, midi=expected_key) == row, "Changed measurement")
    path = root / "returns-v2.json"
    payload = json.dumps(
        {"meta": meta, "cases": cases}, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()
    if not path.exists():
        with path.open("xb") as f:
            f.write(payload)
    require(path.read_bytes() == payload, "Changed results")
    print(p.digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("labels", nargs="+")
    a = parser.parse_args()
    run(a.root, a.labels)
