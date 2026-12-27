"""R48a. Render a fixed, already exposed set and replay the historical M1 scores."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.release import common as c
from research.experiments.velocity.compliance45.models import SUITE
from research.framework import pcm, render
from research.framework import provenance as p

m = c.m
require = c.require
PINS = {
    "06": "446427bb08ce2331e5382e39bee3c92b6ce3a25d50c6ca6bf040c9008e0f727a",
    "impact17": "8229ae8159b333d4fd27b5c21a8ca77e42d6373e3a19d70bb3232e4265c930b4",
    "r32": "cf568f53d65885535f1386ad11e78b94c8ddc0fb2db78cb8f28a55c69a530485",
}
HERE = Path(__file__).resolve().parent
DEFAULT = p.ROOT / "artifacts/rd07/compliance45/f1/engines"


def read(path):
    return json.loads(Path(path).read_bytes())


def panels():
    result = {}
    for tag, pin in PINS.items():
        f = c.BASELINE.parent / ("mapsdev" + tag) / "results.json"
        require(p.digest(f) == pin, "Changed panel")
        data = read(f)
        require(data["split"] == "dev" and not data["options"] and len(data["rows"]) == 402, "Development only")
        require(m.summary(data["rows"]) == data["summary"], "M1 metrics changed")
        result[tag] = data
    return result


def performance(row):
    name = row["id"]
    require(Path(name).name == name and m.partition(row["keys"]) == "dev", "Not a development key")
    group = "random" if row["style"].startswith("P") else "key"
    wav = m.maps.ROOT / group / (name + ".wav")
    midi = wav.with_suffix(".mid").read_bytes()
    require(sha256(midi).hexdigest() == row["midi"], "Different MIDI")
    notes, cc = m.parse(midi)
    require(
        [t[2] for t in notes] == row["keys"] and [t[3] for t in notes] == row["velocities"], "Different notes"
    )
    perf = m.Performance(group, name, row["style"], "dev", notes, cc, {"mid": row["midi"], "wav": row["real"]})
    require(row["pedal"] == perf.pressed and p.digest(wav) == row["real"], "Reference mismatch")
    return perf, wav, m.parse(midi, timeline=True)


def evaluate(row, batch, keep, verify):
    perf, wav, gesture = performance(row)
    digest, signal = batch.performance(*gesture)
    if keep is not None and row["style"] == "RE":
        path = keep / (perf.id + ".npy")
        if not verify:
            with path.open("xb") as out:
                np.save(out, signal.astype("<f4"), allow_pickle=False)
        require(np.array_equal(np.load(path, allow_pickle=False), signal), "Changed listening source")
    measured = m.compare(perf, m.analyze(wav, perf), m.analyze_samples(pcm.RATE, signal[: 9 * pcm.RATE], perf))
    return measured | {"synth": digest}


def provenance(engines, group, model, scope):
    path, identity = group.inspect(engines, model)
    batch = render.Batch(path, backend="avx2")
    sources = (__file__, c.__file__, m.__file__, m.fs.__file__, pcm.__file__, render.__file__, p.__file__)
    meta = {
        "archive": PINS,
        "input": scope,
        "engine": identity,
        "render": batch.descriptor,
        "code": {Path(f).relative_to(p.ROOT).as_posix(): p.digest(f) for f in sources},
    }
    return batch, meta


def run(out, engines, group=SUITE, model="control", repeat=False, workers=3, verify=False):
    require(__debug__ and model in group.names, "Unknown engine")
    sets = panels()
    source = sets["r32"]["rows"]
    rows = [r for r in source if not repeat or r["style"] == "RE"]
    require(len({r["id"] for r in rows}) == len(rows) == (28 if repeat else 402), "Unknown input")
    for d in sets.values():
        require(
            all(
                a[k] == b[k]
                for a, b in zip(source, d["rows"], strict=True)
                for k in ("id", "style", "keys", "pedal", "real", "midi", "velocities")
            ),
            "Incorrect pairs",
        )
    batch, meta = provenance(engines, group, model, "RE" if repeat else "dev")
    proof, series, target = out / "start.json", out / "rows.json", out / "done.json"
    if not verify:
        out.mkdir(parents=True)
        p.write_new(
            proof, {"time": p.timestamp(), "identity": meta, "host": p.environment(), "workers": workers}
        )
    require(read(proof)["identity"] == meta, "Changed inputs")
    started = time.perf_counter()

    def one(row):
        d = evaluate(row, batch, out, verify)
        if model == "control":
            fields = [k for k in sorted(set(row) | set(d)) if row.get(k) != d.get(k)]
            require(not fields, f"R32 replay differs {row['id']} {fields}")
        return d

    with ThreadPoolExecutor(workers) as pool:
        data = list(pool.map(one, rows))
    require(group.inspect(engines, model)[1] == meta["engine"], "Build changed")
    require(len(list(out.glob("*.npy"))) == 28, "Missing repetitions")
    if not verify:
        p.write_new(series, data)
    require(read(series) == data, "Changed results")
    result = {
        "start": p.digest(proof),
        "rows": p.digest(series),
        "count": len(rows),
        "tracks": {f.stem: p.digest(f) for f in sorted(out.glob("*.npy"))},
        "scores": m.summary(data),
    }
    if not verify:
        p.write_new(target, {"time": p.timestamp(), "elapsed": time.perf_counter() - started, "result": result})
    require(read(target)["result"] == result, "Changed manifest")
    print(p.digest(target), result["count"], result["scores"]["RE"]["all"]["rise_mae"])
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--engines", type=Path, default=DEFAULT)
    parser.add_argument("--model", choices=SUITE.names, default="control")
    parser.add_argument("--repeat", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.out, args.engines, model=args.model, repeat=args.repeat, verify=args.verify)
