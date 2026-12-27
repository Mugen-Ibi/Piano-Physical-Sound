"""R45d. Preserve R44b signal boundaries and tabulate both own and common onset measurements."""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.harmonics import lines
from research.framework import provenance as ledger
from research.framework.render import Batch, schedule

from .. import compare
from .. import observations as obs
from ..frame45 import measure as frame
from ..weak_detail import measure as historical
from . import models

RATE, require = compare.RATE, compare.require
RD = ledger.ROOT / "artifacts/rd07"
R44 = RD / "weak44/full1"
R45 = RD / "frame45/checked/rows.json"
PIN = "d6124ae4c9ce15f9b2f961da1975c9de081e7ff35c2d890abb65c21482ccedf9"
NAMES = models.NAMES


def sources(root, old=R44, trace=R45):
    require(__debug__ and ledger.digest(trace) == PIN, "Different R45c records")
    groups, _, prior = historical.sources(old)
    expected = {(r["id"], r["source"]): r for r in historical.read(trace)}
    require(len(expected) == 1146, "Incomplete frame data")
    banks, specs = models.instruments(root / "engines")
    tags = historical.scripts() | {
        Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p)
        for p in (
            models.PLAN,
            Path(__file__).with_name("pole-plan.md"),
            models.__file__,
            __file__,
            frame.__file__,
            historical.__file__,
            Path(frame.__file__).parents[1] / "spectra45/measure.py",
        )
    }
    identity = {
        "weak": prior,
        "frame": PIN,
        "models": specs,
        "scripts": tags,
        "order": list(NAMES),
        "scope": "dev",
        "id": models.ID,
    }
    return groups, banks, expected, identity


def render(bank, events, cue):
    """The same two native calls and filter endpoints as the earlier dynamics study."""
    engine = bank.instance()
    engine.reset()
    n = round((cue + 0.62) * RATE)
    brief = schedule(engine, n, [e for e in events if e.frame < n])
    all_samples = brief if cue else np.concatenate((brief, schedule(engine, RATE * 3 - n, [])))
    require(np.isfinite(all_samples).all() and np.any(all_samples), "Bad rendering")
    return all_samples.astype(float), sha256(all_samples.tobytes()).hexdigest()


def db(x):
    require(np.isfinite(x) and x > 0, "Missing spectral energy")
    return 10 * np.log10(x)


def targets(details):
    return [
        any(abs(line["hz"] - f) <= 3 and abs(line["phase"]) <= 60 for line in details["lines"])
        for f in frame.TARGET
    ]


def extract(y, rate, t, result, *, template=None, background=None, expected=None):
    """Same spectral grid and window lengths as R45c. Do not normalize audio to the recording."""
    c, p, _ = lines.prepare(y, rate, t)
    spec = frame.detect(c)
    if expected is not None:
        require(
            targets(spec) == targets(expected) and t == expected["t"] and rate == expected["rate"],
            "Previous phase test or clock differs",
        )
        for field in ("target_sum", "band"):
            np.testing.assert_allclose(spec[field], expected[field], rtol=0, atol=1.0e-10)
    # Two distinct high-frequency metrics. Preserve the previous native grid ("bright").
    body = y[round(rate * (t + 0.02)) : round(rate * (t + 0.02)) + round(rate * 0.18)]
    side, mid = np.mean(np.diff(body, axis=1) ** 2), np.mean(body.sum(axis=1) ** 2)
    data = {
        "time": t,
        "body": result["level"],
        "attack": result["level"] + result["attack"],
        "bright": result["bright"],
        "late": result["late"] - result["level"],
        "crest": result["crest"],
        "stereo": db(side / mid) if side > 0 and mid > 0 else None,
        "identical_lr": bool(np.array_equal(y[:, 0], y[:, 1])),
        "targets": targets(spec),
        "h2": spec["band"][0],
        "high": db(p[0, 2000:16000].sum() / p[0, 20:16000].sum()),
        "concentration": spec["target_sum"][0] - spec["band"][0],
        "h2_late": np.diff(spec["band"][:2])[0],
        "h2_end": spec["band"][2] - spec["band"][0],
        "all_late": db(p[1, 20:16000].sum() / p[0, 20:16000].sum()),
        "all_end": db(p[2, 20:16000].sum() / p[0, 20:16000].sum()),
    }
    if background is not None:
        data["margin"] = db(p[0, 2000:4000].sum() / background)
        require(
            expected is not None
            and abs(data["margin"] - (expected["band"][0] - expected["background"])) < 1e-9,
            "Reference background differs",
        )
    # Only match peaks at fixed, independently supplied strong-strike frequencies.
    if template is not None:
        data["wire_count"] = len(template)
        picked = [
            z
            for z in spec["lines"]
            if abs(z["phase"]) <= 60
            and np.any(abs(template - z["hz"]) <= 6)
            and np.all(abs(frame.TARGET - z["hz"]) > 12)
        ]
        data["moving_hits"] = len(picked)
        data["moving_drop"] = float(np.median([z["drop"] for z in picked])) if picked else None
    return data


def anchor(y, rate, t, key):
    _c, p, _ = lines.prepare(y, rate, t)
    f = lines.persistent(p)
    order = lines.template(f, p[0], 440 * 2 ** ((key - 69) / 12))
    return f[(f >= 2000) & (f < 4000) & (order > 0)]


def one(group, banks, reference):
    templates = {}
    out = []
    for path, events, r in group:
        row = {k: r[k] for k in ("id", "set", "v", "key", "sha", "t", "dyn", "ped", "mid") if k in r}
        cue, key = r["t"], r["key"]
        rate, signal = obs.fs.read(path, seconds=3)
        historical.check_prior(signal, rate, cue, r["real"], True)
        y = obs.common.highpass(rate, signal)
        actual = reference[r["id"], r["set"]]
        require(actual["sha"] == r["sha"] and actual["key"] == key, "Wrong reference")
        i = round(rate * actual["t"])
        j = i + round(rate * 2.1) if not cue else round(0.11 * rate)
        background = lines.power(lines.spectrum(frame.frame(y, rate, j, 0, 180), rate))[2000:4000].sum()
        if historical.strong(r):
            templates["real"] = anchor(y, rate, actual["t"], key)
        row["real"] = extract(
            y, rate, actual["t"], r["real"], background=background, template=templates["real"], expected=actual
        )
        for name, bank in banks.items():
            signal, pcm = render(bank, events, cue)
            shared = r["control"]["start"]
            result = obs.measure(signal, RATE, cue, shared, aux=True)
            own = obs.measure(signal, RATE, cue, aux=True)
            expected = None
            if name == "control":
                require(
                    pcm == r["control"]["hash"]
                    and shared == own["start"]
                    and all(np.array_equal(z, r["control"][k]) for k, z in result.items()),
                    f"R44b control changed {r['id']}",
                )
                if not cue and row["v"] in (12, 111):
                    expected = reference[r["id"], "control"]
                    require(expected["sha"] == pcm, "Different R45c synthesis")
            y = obs.common.highpass(RATE, signal)
            if historical.strong(r) and name == "control":
                templates["common"] = anchor(y, RATE, shared, key)
            fixed = extract(y, RATE, shared, result, template=templates["common"], expected=expected)
            private = (
                fixed
                if shared == own["start"]
                else extract(y, RATE, own["start"], own, template=templates["common"])
            )
            row[name] = {"pcm": pcm, "peak": result["peak"], "common": fixed, "own": private}
        out.append(row)
    return out


def measure(root, jobs, old, trace):
    stamp = time.monotonic()
    groups, libs, expected, identity = sources(root, old, trace)
    banks = {name: Batch(path, backend="avx2") for name, path in libs.items()}
    setup = banks["control"].descriptor
    require(all(b.descriptor == setup for b in banks.values()) and setup["rate"] == RATE, "Different setup")
    folder = root / "audio"
    folder.mkdir(parents=True)
    ledger.write_new(
        folder / "start.json",
        {
            "start": ledger.timestamp(),
            "identity": identity,
            "jobs": jobs,
            "descriptor": setup,
            "format": "raw float32 stereo",
            "environment": ledger.environment(),
        },
    )
    count = 0
    with (
        (folder / "rows.jsonl").open("x", encoding="utf8", newline="\n") as stream,
        ThreadPoolExecutor(jobs) as pool,
    ):
        for i, items in enumerate(pool.map(lambda g: one(g, banks, expected), groups.values()), 1):
            for row in items:
                print(
                    json.dumps(row, default=compare.plain, allow_nan=False, separators=(",", ":")), file=stream
                )
                count += 1
            if i % 10 == 0:
                stream.flush()
                print(i, len(groups), count, flush=True)
    require(count == 970 and identity == sources(root, old, trace)[3], "Inputs changed")
    ledger.write_new(
        folder / "finish.json",
        {
            "start": ledger.digest(folder / "start.json"),
            "rows": ledger.digest(folder / "rows.jsonl"),
            "count": count,
            "elapsed": time.monotonic() - stamp,
            "finish": ledger.timestamp(),
        },
    )


def replay(root, old=R44, trace=R45):
    folder = root / "audio"
    start, end = [historical.read(folder / (key + ".json")) for key in ("start", "finish")]
    require(
        end["start"] == ledger.digest(folder / "start.json")
        and end["rows"] == ledger.digest(folder / "rows.jsonl"),
        "Damaged recording",
    )
    groups, _libs, _, identity = sources(root, old, trace)
    require(identity == start["identity"], "Source changed")
    rows = [json.loads(b) for b in (folder / "rows.jsonl").read_bytes().splitlines()]
    require(len(rows) == end["count"] == 970 and len({r["id"] for r in rows}) == 970, "Incomplete rows")
    for r, (_, _, s) in zip(rows, (item for group in groups.values() for item in group), strict=True):
        require(
            all(r.get(key) == s.get(key) for key in ("id", "set", "key", "v", "t", "dyn", "ped", "sha", "mid"))
            and s["control"]["hash"] == r["control"]["pcm"],
            "Different controls",
        )
        for name in NAMES:
            require(len(r[name]["pcm"]) == 64 and r[name]["peak"] > 0, "Missing output")
    return rows, start, end


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=3)
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--weak", type=Path, default=R44)
    parser.add_argument("--trace", type=Path, default=R45)
    args = parser.parse_args()
    if not args.verify:
        measure(args.root, args.jobs, args.weak, args.trace)
    print(replay(args.root, args.weak, args.trace)[2])
