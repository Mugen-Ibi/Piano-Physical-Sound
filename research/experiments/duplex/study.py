"""R47a. Archive the finite set of physical inputs independently of the numerical solver."""

import argparse
import csv
import gzip
import json
import math
import time
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import provenance as p
from research.framework import variant
from research.parameters import probe

from . import model as m

BASE = "343395634626770e59993156249754617a36f763"
TREE = "3810c9132c875455335fa9fff13b930e68a8db35"
HERE = Path(__file__).resolve().parent
KEYS = tuple(range(62, 109))
WINDOWS = [f"{i}-{j}" for i, j in m.WINDOWS]
require = m.require


def rules():
    return {
        f.name: p.digest(f)
        for f in (HERE / "plan.md", HERE / "model.py", HERE / "test_model.py", Path(__file__))
    }


def read_grid(folder, name, fields):
    rows = {}
    with (folder / (name + ".csv")).open(encoding="ascii", newline="") as stream:
        for row in csv.DictReader(stream):
            key = int(row["key"])
            if key in KEYS and (name == "scale" or int(row["n"]) == 2):
                require(key not in rows, "duplicate partial")
                rows[key] = {k: float(np.float32(row[k])) for k in fields}
    require(tuple(rows) == KEYS, "incomplete or disordered grid")
    return rows


def extract(folder):
    scale = read_grid(folder, "scale", ("f", "b", "length", "strings"))
    modes = read_grid(folder, "modes", ("fn", "n", "wire", "bridge", "wire1", "wire2", "wire3"))
    return {str(k): scale[k] | modes[k] for k in KEYS}


def acquire(folder, source):
    model = variant.identity(source)
    require(
        model["source"]["commit"] == BASE and model["source"]["engine_tree"] == TREE and model["changes"] == [],
        "expected unmodified baseline",
    )
    folder.mkdir(parents=True)
    record = probe.probe(source, folder / "native", grids=("scale", "modes"))
    require(model == record["model"], "native identity changed")
    payload = {
        "schema": 1,
        "source": BASE,
        "tree": TREE,
        "grid": record,
        "parameters": extract(folder / "native"),
    }
    p.write_new(folder / "inputs.json", payload)


def describe(values):
    x = np.array(values)
    require(x.size == len(KEYS) and np.isfinite(x).all(), "missing key")
    return {
        "lo": float(x.min()),
        "median": float(np.median(x)),
        "hi": float(x.max()),
        "absolute_median": float(np.median(np.abs(x))),
        "above": int((np.abs(x) > 1).sum()),
        "positive": int((x > 0).sum()),
        "negative": int((x < 0).sum()),
    }


def observations(notes):
    records = {}
    for key, note in notes.items():
        studies = {}
        for label in m.CONDITIONS:
            obj = m.course(note, label)
            trials = {
                ("continuous" if rate is None else str(rate)): m.measure(obj, rate) for rate in (None, *m.RATES)
            }
            studies[label] = {
                "hz": obj.hz.tolist(),
                "loss": obj.rates.tolist(),
                "port": obj.port.tolist(),
                "runs": trials,
            }
        records[key] = studies
    return records


def ratio(studies, label, t, window):
    return 10 * math.log10(
        studies[label]["runs"][t]["flow"][window] / studies["main"]["runs"][t]["flow"][window]
    )


def statistics(data):
    continuous = {}
    error = {}
    tolerance = {}
    for arm in m.CONDITIONS:
        per_window = {
            w: describe([ratio(item, arm, "continuous", w) for item in data.values()]) for w in WINDOWS
        }
        tail = describe(
            [max(v[1] for v in item[arm]["runs"]["continuous"]["state"].values()) for item in data.values()]
        )
        detune = describe(
            [1200 * math.log2(item[arm]["hz"][-2] / item[arm]["hz"][1]) for item in data.values()]
        )
        continuous[arm] = {
            "flow_change_db": per_window,
            "max_tail_fraction_at_samples": tail,
            "offset_cents": detune,
        }
    for sample in ("continuous", *map(str, m.RATES)):
        tolerance[sample] = max(
            row[-1]
            for item in data.values()
            for obj in item.values()
            for row in obj["runs"][sample]["state"].values()
        )
        if sample == "continuous":
            continue
        items = []
        for k, item in data.items():
            for arm in m.CONDITIONS:
                measured = item[arm]["runs"][sample]["flow"]
                expected = item[arm]["runs"]["continuous"]["flow"]
                for w in WINDOWS:
                    raw = 10 * math.log10(measured[w] / expected[w])
                    effect = ratio(item, arm, sample, w) - ratio(item, arm, "continuous", w)
                    items.append({"key": k, "case": arm, "window": w, "raw": raw, "effect": effect})
        error[sample] = {
            k: {
                "max_abs_row": max(items, key=lambda x: abs(x[k])),
                "median_abs": float(np.median([abs(x[k]) for x in items])),
            }
            for k in ("raw", "effect")
        }
    primary = continuous["spread"]["flow_change_db"]
    selected = [w for w in ("20-200", "420-600") if 2 * primary[w]["above"] > len(KEYS)]
    return {
        "majority": selected,
        "continuous": continuous,
        "energy_error": tolerance,
        "integration_db": error,
        "trials": len(KEYS) * len(m.CONDITIONS) * (len(m.RATES) + 1),
    }


def verify_inputs(folder):
    raw = json.loads((folder / "inputs.json").read_bytes())
    require(
        raw["source"] == BASE and raw["tree"] == TREE and set(map(int, raw["parameters"])) == set(KEYS),
        "wrong input coverage",
    )
    ref = raw["grid"]["model"]
    require(
        ref["source"]["commit"] == BASE and ref["source"]["engine_tree"] == TREE and not ref["changes"],
        "changed source",
    )
    if (folder / "native").exists():
        for name, tag in raw["grid"]["export"].items():
            require(p.digest(folder / "native" / (name + ".csv")) == tag, "CSV changed")
        require(raw["parameters"] == extract(folder / "native"), "selection changed")
    return {str(k): raw["parameters"][str(k)] for k in KEYS}


def trial(folder, verify):
    start = time.monotonic()
    initial = rules()
    inputs = folder / "inputs.json"
    stage = folder / "start.json"
    if not verify:
        p.write_new(
            stage,
            {"started": p.timestamp(), "inputs": p.digest(inputs), "rules": initial, "host": p.environment()},
        )
    origin = json.loads(stage.read_bytes())
    require(origin["rules"] == initial and origin["inputs"] == p.digest(inputs), "inputs changed")
    data = observations(verify_inputs(folder))
    raw = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    archive = folder / "responses.json.gz"
    if not verify:
        with archive.open("xb") as out:
            out.write(gzip.compress(raw, mtime=0))
    require(gzip.decompress(archive.read_bytes()) == raw, "different energy histories")
    summary = dict(
        schema=1,
        study="R47a",
        initial=p.digest(stage),
        inputs=origin,
        columns=["speaking", "tails", "board", "wire", "balance_error"],
        responses=sha256(raw).hexdigest(),
        archive=p.digest(archive),
        **statistics(data),
    )
    require(rules() == initial and p.digest(inputs) == origin["inputs"], "changed during calculation")
    dest = folder / "summary.json"
    if not verify:
        p.write_new(dest, summary)
        p.write_new(folder / "finish.json", {"summary": p.digest(dest), "seconds": time.monotonic() - start})
    require(
        summary == json.loads(dest.read_bytes())
        and p.digest(dest) == json.loads((folder / "finish.json").read_bytes())["summary"],
        "report changed",
    )
    print(p.digest(dest), summary["majority"], summary["energy_error"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--source", type=Path)
    group.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.source:
        acquire(args.folder, args.source)
    trial(args.folder, args.verify)
