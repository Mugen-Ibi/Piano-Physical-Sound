"""Pair new instruments with R37d without fitting the detector to any candidate."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np

from research.framework.render import Batch, schedule
from research.framework import provenance as ledger
from research.experiments.release import verify as legacy
from . import observations as obs

require = obs.common.require
HERE = Path(__file__).resolve().parent
RATE = 48000
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108)}
FIELDS = ("level", "bright", "center", "attack", "late")
ENDPOINTS = {"maps": [("P", "F")], "b1": [(12, 111), (12, 56), (56, 111)]}


def plain(x):
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, np.generic):
        return x.item()
    raise TypeError(type(x))


def old_cohort(work):
    # Pin every known source before any new measurement, not just its basename.
    identity = legacy.verify("velocity", work)
    rows = [json.loads(x) for x in (work / "rows.jsonl").read_bytes().splitlines()]
    items = list(obs.items())
    require(len(items) == len(rows) == 970, "Wrong number of trials")
    for (info, path, t, events), row in zip(items, rows, strict=True):
        expected = info.get("expected", row["sha"])
        require(all(row[k] == v for k, v in info.items() if k != "expected")
                and expected == row["sha"] == ledger.digest(path), "Different reference or performance")
    return identity, [(record, t, events) for (_, _, t, events), record in zip(items, rows, strict=True)]


def sources():
    deps = [__file__, obs.__file__, obs.common.__file__, obs.m.__file__, obs.fs.__file__, obs.cohort.__file__,
            legacy.__file__, ledger.ROOT / "research/framework/render.py"]
    return {Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in deps}


def spectral_peak(signal, t, key):
    # One tapered, fixed-duration observation. It resolves a dominant *region*.
    # It cannot identify the fundamental of an individual detuned wire.
    hz = 440 * 2 ** ((key - 69) / 12)
    begin = round(RATE * (t + .04))
    s = signal[begin:begin + round(RATE * .4)]
    require(len(s) == 19200, "Missing peak window")
    n = 131072
    p = np.sum(abs(np.fft.rfft(s * np.hanning(len(s))[:, None], n=n, axis=0)) ** 2, axis=1)
    width = 2 ** (70 / 1200.)
    low, high = int(np.ceil(n * hz / RATE / width)), int(np.floor(n * hz / RATE * width))
    i = low + int(p[low:high+1].argmax())
    l, c, r = np.log(np.maximum(p[i-1:i+2], 1.e-100))
    curvature = 2*c-l-r
    ok = low < i < high and curvature > 0 and p[i] > p.sum()*1.e-6
    if not ok:
        return None
    return float(1200 * np.log2((i + .5*(r-l)/curvature) * RATE / n / hz))


def one(source, banks, control):
    row, t, events = source
    short = round((t + .62) * RATE)
    events = [e for e in events if e.frame < short]
    out = {k: row[k] for k in ("set", "key", "id", "sha", "mid", "ped", "dyn", "v", "real", "S", "K") if k in row}
    out["t"] = t
    out["old"] = row["B"]
    origin = row["B"]["start"]
    for name, bank in banks.items():
        engine = bank.instance()
        engine.reset()
        brief = schedule(engine, short, events)
        if not t:
            long = np.concatenate((brief, schedule(engine, RATE * 3 - short, [])))
        else:
            long = brief
        require(np.isfinite(long).all() and abs(long).max() > 0, "Bad synthesis")
        signal = long.astype(float)
        # Reproduce the actual endpoint of the old zero-phase filter.
        x = obs.measure(signal, RATE, t, origin, aux=True)
        if name == control:
            check = obs.measure(signal, RATE, t, aux=True)
            require(all(np.array_equal(v, row["B"][k]) for k, v in check.items()),
                    "R37 reference mismatch at " + row["id"])
            require(x["start"] == check["start"], "Changed onset")
        inner = obs.measure(signal[:short], RATE, t, origin) if not t else x
        x["short"] = {k: inner[k] for k in (*FIELDS, "erb")}
        if not t:
            x["pitch"] = spectral_peak(signal, origin, row["key"])
            late = signal[round((origin + .85)*RATE):round((origin + 1.05)*RATE)]
            require(len(late) == round(.2 * RATE), "Missing late time window")
            x["tail"] = obs.fs.db((late*late).mean()) - x["level"]
        x["hash"] = sha256(long.tobytes()).hexdigest()
        out[name] = x
    return out


def measure(root, version, old, plan, instruments, identities, control="control", jobs=2):
    require(control in instruments and set(instruments) == set(identities), "Invalid identities")
    stamp = time.monotonic()
    old_identity, cases = old_cohort(old)
    banks = {k: Batch(v, backend="avx2") for k, v in instruments.items()}
    config = {k: b.descriptor for k, b in banks.items()}
    require(all(v == config[control] and v["rate"] == RATE for v in config.values()), "Settings differ")
    root.mkdir(parents=True)
    start = dict(id=version, started=ledger.timestamp(), jobs=jobs, backend=config[control],
                 samples="raw float32, stereo", names=list(instruments), control=control,
                 plan=ledger.digest(plan), scripts=sources(), original=old_identity, instruments=identities,
                 environment=ledger.environment())
    ledger.write_new(root / "start.json", start)
    rows = root / "rows.jsonl"
    with rows.open("x", encoding="utf8", newline="\n") as fp, ThreadPoolExecutor(jobs) as pool:
        for i, row in enumerate(pool.map(lambda c: one(c, banks, control), cases)):
            print(json.dumps(row, default=plain, allow_nan=False, separators=(",", ":")), file=fp, flush=True)
            if i % 100 == 0:
                print(version, i+1, flush=True)
    require(start["scripts"] == sources() and start["plan"] == ledger.digest(plan), "Changed analysis")
    ledger.write_new(root / "finish.json", dict(rows=ledger.digest(rows), start=ledger.digest(root/"start.json"),
                                              count=len(cases), elapsed=time.monotonic()-stamp))


def load(root, version, plan, identities):
    end = json.loads((root/"finish.json").read_bytes())
    start = json.loads((root/"start.json").read_bytes())
    require(end["start"] == ledger.digest(root/"start.json") and end["rows"] == ledger.digest(root/"rows.jsonl")
            and start["scripts"] == sources() and start["plan"] == ledger.digest(plan)
            and start["id"] == version and start["instruments"] == identities,
            "Changed run")
    rows = [json.loads(line) for line in (root/"rows.jsonl").read_bytes().splitlines()]
    require(len(rows) == end["count"] == len(set(r["id"] for r in rows)) == 970, "Wrong cohort")
    return start, end, rows
