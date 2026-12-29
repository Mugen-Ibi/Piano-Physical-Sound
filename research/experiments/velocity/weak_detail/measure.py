"""R44c. Re-render the fixed R44b pairs and check the measurements against the original cohort."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.framework.render import Batch, schedule

from .. import compare
from .. import observations as obs
from ..weak import audio, models
from . import features

PLAN = ledger.ROOT / "docs/rd07/weak-components-plan.md"
ORIGINAL = ledger.ROOT / "research/measurements/rd07/weak-response.json"
HARMONICS = Path(features.lines.__file__).with_name("summary.json")
NAMES = ("control", "edge", "curve", "joint")
RATE = compare.RATE
require = compare.require


def read(path):
    return json.loads(path.read_bytes())


def scripts():
    paths = [
        __file__,
        PLAN,
        features.__file__,
        features.lines.__file__,
        features.sensitivity.__file__,
        audio.__file__,
        models.__file__,
        HARMONICS,
        ORIGINAL,
        ledger.__file__,
        ledger.ROOT / "research/framework/native.py",
    ]
    return compare.sources() | {Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in paths}


def sources(weak):
    require(__debug__, "Reference checks need assertions")
    old, end, rows = audio.read(weak)
    frozen = read(ORIGINAL)
    require(
        frozen["sound"]["end"]["rows"] == end["rows"] and frozen["sound"]["start"]["names"] == old["names"],
        "R44b observation changed",
    )
    require(all(r["control"] == r["shift"] for r in rows), "Una corda was active")
    cases = list(obs.items())
    seen = {}
    for datum, row in zip(cases, rows, strict=True):
        item, path, cue, events = datum
        require(
            all(row[k] == v for k, v in item.items() if k != "expected")
            and row["sha"] == item.get("expected", row["sha"]) == ledger.digest(path)
            and row["t"] == cue
            and bool(cue) == (row["set"] == "maps"),
            "Changed event or recording",
        )
        seen.setdefault((row["set"], row["key"]), []).append((path, events, row))
    for group in seen.values():
        group.sort(key=lambda z: int(not strong(z[-1])))
        require(strong(group[0][2]) and sum(strong(r) for _, _, r in group) == 1, "Missing anchor")
    previous = read(HARMONICS)["identity"]
    hashes = {
        source: sha256(
            "".join(r["sha"] + r.get("mid", "") for r in rows if r["set"] == source).encode()
        ).hexdigest()
        for source in ("maps", "b1")
    }
    require(len(seen) == 118 and hashes == previous["data"], "R40a cohort")
    libs = models.instruments(weak / "engines")[0]
    return seen, libs, {"signals": hashes, "input": end, "models": {n: ledger.digest(libs[n]) for n in NAMES}}


def strong(r):
    return r.get("dyn", r["v"]) in ("F", 111)


def waveform(bank, events, prior, cue):
    engine = bank.instance()
    engine.reset()
    frames = round((cue + 0.62) * RATE)
    brief = schedule(engine, frames, [e for e in events if e.frame < frames])
    samples = brief if cue else np.concatenate((brief, schedule(engine, RATE * 3 - frames, [])))
    require(sha256(samples.tobytes()).hexdigest() == prior["hash"], "R44b synthetic signal changed")
    return samples.astype(float)


def check_prior(signal, rate, cue, prior, actual):
    measured = obs.measure(signal, rate, cue, None if actual else prior["start"], aux=True)
    require(all(np.array_equal(measured[k], prior[k]) for k in measured), "New R37/R44b feature mismatch")


def group_job(items, banks):
    rows, templates = [], {}
    for path, events, r in items:
        row = {k: r[k] for k in ("id", "set", "key", "v", "dyn", "ped", "t", "sha", "mid") if k in r}
        k, cue = r["key"], r["t"]
        row["before"] = [[e.frame, e.kind, e.number, e.value] for e in events if e.frame < round(cue * RATE)]
        rate, raw = obs.fs.read(path, seconds=3)
        check_prior(raw, rate, cue, r["real"], True)
        row["real"] = features.assess(raw, rate, cue, k, r["real"], "real", templates, create=strong(r))
        # Re-render every candidate. Reuse a feature calculation only if the whole
        # PCM buffer and all previously measured fields match for this same strike.
        cache = {}
        row["pcm"] = {}
        for name in NAMES:
            prior = r[name]
            signal = waveform(banks[name], events, prior, cue)
            key = row["pcm"][name] = prior["hash"]
            if key not in cache:
                check_prior(signal, RATE, cue, prior, False)
                rec = features.assess(
                    signal, RATE, cue, k, prior, "control", templates, create=(name == "control" and strong(r))
                )
                if not cue:
                    require(rec["pitch"] == prior["pitch"], "Lost R44b tone estimate")
                cache[key] = (prior, rec)
            expected, row[name] = cache[key]
            require(prior == expected, "Equal signal with different features")
        require(r["v"] < 32 or len(cache) == 1, "Unexpected strong or medium change")
        rows.append(row)
    return rows


def record(root, weak, jobs):
    start = time.monotonic()
    groups, libs, identity = sources(weak)
    banks = {n: Batch(libs[n], backend="avx2") for n in NAMES}
    setup = banks["control"].descriptor
    require(all(b.descriptor == setup for b in banks.values()) and setup["rate"] == RATE, "Different builds")
    root.mkdir(parents=True)
    meta = {
        "id": "R44c",
        "scope": "development",
        "workers": jobs,
        "scripts": scripts(),
        "identity": identity,
        "setup": setup,
        "started": ledger.timestamp(),
        "environment": ledger.environment(),
    }
    ledger.write_new(root / "start.json", meta)
    count = 0
    with (
        (root / "rows.jsonl").open("x", encoding="utf8", newline="\n") as file,
        ThreadPoolExecutor(jobs) as pool,
    ):
        for i, rows in enumerate(pool.map(lambda group: group_job(group, banks), groups.values()), 1):
            for row in rows:
                print(json.dumps(row, allow_nan=False, default=compare.plain, separators=(",", ":")), file=file)
                count += 1
            if i % 10 == 0:
                file.flush()
                print(i, len(groups), count, flush=True)
    require(count == 970 and meta["scripts"] == scripts() and identity == sources(weak)[2], "Study changed")
    ledger.write_new(
        root / "finish.json",
        {
            "rows": ledger.digest(root / "rows.jsonl"),
            "count": count,
            "start": ledger.digest(root / "start.json"),
            "elapsed": time.monotonic() - start,
        },
    )


def replay(root, weak):
    start, end = (read(root / (name + ".json")) for name in ("start", "finish"))
    groups, _, identity = sources(weak)
    file = root / "rows.jsonl"
    require(
        start["scripts"] == scripts()
        and start["identity"] == identity
        and end["rows"] == ledger.digest(file)
        and end["start"] == ledger.digest(root / "start.json")
        and end["count"] == 970,
        "R44c identity",
    )
    rows = [json.loads(line) for line in file.read_bytes().splitlines()]
    prior = (r for cases in groups.values() for _, _, r in cases)
    for r, s in zip(rows, prior, strict=True):
        require(
            all(r.get(k) == s.get(k) for k in ("id", "v", "t", "set", "dyn", "key", "sha", "mid", "ped"))
            and r["pcm"] == {name: s[name]["hash"] for name in NAMES},
            "Reordered or missing record",
        )
    return start, end, rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("weak", type=Path)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 6))
    p.add_argument("--verify", action="store_true")
    a = p.parse_args()
    if not a.verify:
        record(a.root, a.weak, a.jobs)
    print(replay(a.root, a.weak)[1])
