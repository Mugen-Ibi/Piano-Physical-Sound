"""R45g. Keep measured sample sequences, material predictions, and integration errors separate."""

from __future__ import annotations

import argparse
import gzip
import json
import time
from functools import lru_cache
from itertools import product
from pathlib import Path

import numpy as np

from research.framework import observation
from research.framework import provenance as p

from ..compliance45.models import SUITE
from . import spectrum as s

ID = "R45g"
HERE = Path(__file__).resolve().parent
BRANCHES = ("control", "none")
CASES = (*BRANCHES, "bare")
KEYS = range(21, 109)
SPEEDS = range(1, 6)
HZ = (44100, 48000, 88200, 96000)
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108), "transition": (62, 72)}


def read(path):
    return json.loads(path.read_bytes())


def require(ok, why):
    if not ok:
        raise ValueError(why)


def rows(name):
    require(name in BRANCHES, name)
    return product(KEYS, SPEEDS, HZ, (0, 1) if name == "control" else (0,))


def stimulus(name):
    cells = [" ".join(map(str, r)) for r in rows(name)]
    return (str(len(cells)) + "\n" + "\n".join(cells) + "\n").encode("ascii")


def parameters(folder, name, out):
    engines = folder / "engines"
    SUITE.inspect(engines, name)
    scripts = [
        HERE / q
        for q in ("plan.md", "study.py", "spectrum.py", "test_spectrum.py", "CMakeLists.txt", "shock.cpp")
    ]
    return (
        engines / name,
        out / name,
        scripts,
        {f.name: f.read_bytes() for f in scripts[-2:]},
        stimulus(name),
        ID + "-" + name,
        {"shock45": ["pulses.txt"]},
    )


def controls(folder, out):
    return {n: observation.verify(*parameters(folder, n, out)) for n in BRANCHES}


def pulses(folder, out):
    sources = controls(folder, out)
    result = {}
    paired = {}
    for name in BRANCHES:
        with (out / name / "pulses.txt").open(encoding="ascii") as log:
            for row, line in zip(rows(name), log, strict=True):
                parts = line.split()
                require(tuple(map(int, parts[:4])) == row, "Missing strike")
                k, v, hz, bare = row
                vals = np.asarray(parts[4:], dtype=np.float32).astype(float)
                u, f, m, exponent, hyst, hardness, stiffness = map(float, vals[:7])
                force = vals[7:-1]
                end = float(vals[-1])
                require(
                    np.isfinite(vals).all() and 1 <= u <= 127 and 20 < f < 5000 and len(force) > 1,
                    "Invalid record",
                )
                if bare:
                    require(stiffness == hardness, "Bare stiffness differs")
                if not bare and (v >= 4 or k >= 84):
                    # Check the two outside-region variants including signed zeros.
                    token = vals.tobytes()
                    require(paired.setdefault(row, token) == token, "Different waveform outside S and L")
                law = "bare" if bare else name
                model = s.Hammer(m, stiffness, exponent, hyst)
                properties = {
                    "command": u,
                    "fundamental": f,
                    "kg": m,
                    "power": exponent,
                    "s_per_m": hyst,
                    "hardness": hardness,
                    "stiffness": stiffness,
                }
                cell = result.setdefault((law, k, v), {"params": properties, "hammer": model, "rates": {}})
                require(cell["params"] == properties and hz not in cell["rates"], "Changed parameters")
                cell["rates"][hz] = (force, end)
    require(
        set(result) == set(product(CASES, KEYS, SPEEDS))
        and all(set(cell["rates"]) == set(HZ) for cell in result.values()),
        "Incomplete impact grid",
    )
    return sources, result


def predict(records):
    cache = lru_cache(maxsize=None)(s.continuous)
    for (law, k, v), item in sorted(records.items()):
        m = item["hammer"]
        ref = cache(m, v)
        samples = {}
        for hz, (force, end) in sorted(item["rates"].items()):
            y = s.sampled(hz, v, m.kg, force, end)
            y["frequency_change_pct"] = 100 * (y["hz"] / ref["hz"] - 1)
            y["rebound_delta"] = y["rebound"] - ref["rebound"]
            y["impulse_delta_pct"] = 100 * (y["impulse_Ns"] / ref["impulse_Ns"] - 1)
            y["peak_delta_pct"] = 100 * (y["peak_N"] / ref["peak_N"] - 1)
            samples[str(hz)] = y
        yield {
            "law": law,
            "midi": k,
            "speed": v,
            "hammer": k - 20,
            "params": item["params"],
            "reference": ref,
            "rates": samples,
        }


def describe(xs):
    y = np.asarray(list(xs), float)
    if len(y) < 1 or not np.isfinite(y).all():
        raise ValueError("Invalid summary")
    return {"count": len(y), "median": float(np.median(y)), "min": float(y.min()), "max": float(y.max())}


def summarize(rows):
    index = {(x["law"], x["midi"], x["speed"]): x for x in rows}
    require(len(index) == len(rows) and set(index) == set(product(CASES, KEYS, SPEEDS)), "Duplicate inputs")
    output = {}
    for law in CASES:
        study = output[law] = {}
        cases = [x for x in rows if x["law"] == law]
        study["indicators"] = {
            k: describe(x["reference"][k] for x in cases)
            for k in ("df", "dr", "residual", "peak_N", "rebound", "duration_s")
        }
        study["indicators"]["max_impulse_check"] = max(abs(x["reference"]["integral_rel"][1]) for x in cases)
        study["indicators"]["holds"] = [[x["midi"], x["speed"]] for x in cases if x["reference"]["hold"]]
        study["indicators"]["above_limit"] = [[x["midi"], x["speed"]] for x in cases if x["reference"]["limit"]]
        for clock in ("reference", *map(str, HZ)):

            def take(x, clock=clock):
                return x[clock] if clock == "reference" else x["rates"][clock]

            hz = np.array([[take(index[law, k, v])["hz"] for v in SPEEDS] for k in KEYS])
            table = {}
            for band, (lo, hi) in BANDS.items():
                freq = hz[lo - 21 : hi - 20]
                span = freq[:, -1] - freq[:, 0]
                steps = np.diff(12 * np.log2(freq), axis=0)
                peak = np.unravel_index(abs(steps).argmax(), steps.shape)
                table[band] = {
                    "frequency_Hz": list(map(describe, freq.T)),
                    "span_Hz": describe(span),
                    "span_octaves": describe(np.log2(freq[:, -1] / freq[:, 0])),
                    "nonincreasing": [
                        [lo + int(i), int(j) + 1] for i, j in np.argwhere(np.diff(freq, axis=1) <= 0)
                    ],
                    "largest_step_semitones": [lo + int(peak[0]), int(peak[1]) + 1, float(steps[peak])],
                }
                if clock != "reference":
                    subset = [take(x) for x in cases if lo <= x["midi"] <= hi]
                    table[band]["errors"] = {
                        key: describe(x[key] for x in subset)
                        for key in (
                            "frequency_change_pct",
                            "rebound_delta",
                            "impulse_delta_pct",
                            "peak_delta_pct",
                            "momentum_error",
                        )
                    }
                    table[band]["at_limit"] = sum(int(x["limit"]) for x in subset)
                    table[band]["edge"] = sum(int(x["band_edge"]) for x in subset)
            study[clock] = table
    return output


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def measure(folder, out, check):
    inputs, records = pulses(folder, out)
    proof = out / "analysis.json"
    if not check:
        p.write_new(proof, {"time": p.timestamp(), "host": p.environment(), "inputs": inputs})
    require(read(proof)["inputs"] == inputs, "Changed observation")
    start = time.monotonic()
    data = list(predict(records))
    stats = summarize(data)
    duration = time.monotonic() - start
    require(controls(folder, out) == inputs, "Changed observer")
    path = out / "predictions.json.gz"
    binary = encode(data)
    if not check:
        with path.open("xb") as stream:
            stream.write(gzip.compress(binary, compresslevel=9, mtime=0))
    require(gzip.decompress(path.read_bytes()) == binary, "Different numerical results")
    result = {
        "id": ID,
        "start": p.digest(proof),
        "data": p.digest(path),
        "size": len(data),
        "model": SUITE.source,
        "bands": stats,
        "hold": any(
            bool(d["indicators"]["holds"]) or any(d[str(h)]["all"]["edge"] for h in HZ) for d in stats.values()
        ),
    }
    report = out / "summary.json"
    if not check:
        p.write_new(report, result | {"seconds": duration, "time": p.timestamp()})
    saved = read(report)
    require(result == {k: v for k, v in saved.items() if k not in ("seconds", "time")}, "Different summary")
    for law, study in stats.items():
        d = study["indicators"]
        print(law, len(d["holds"]), len(d["above_limit"]), d["df"]["max"], d["dr"]["max"])
    print(ID, p.digest(report), result["hold"], duration)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("mode", choices=("record", "check", "measure", "verify"))
    a.add_argument("panel", type=Path)
    a.add_argument("output", type=Path)
    opts = a.parse_args()
    out = opts.output.resolve()
    if opts.mode == "record":
        out.mkdir(parents=True)
        for name in BRANCHES:
            observation.run(*parameters(opts.panel, name, out), jobs=1)
    if opts.mode in ("record", "check"):
        print(len(pulses(opts.panel, out)[1]))
    else:
        measure(opts.panel, out, opts.mode == "verify")
