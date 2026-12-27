"""R43b. Recreate the locked R40c/R42 notes and vary only the measurement anchors."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import provenance as ledger
from research.framework.render import Batch, Event, schedule
from research.reproduce import canonical

from .. import compare
from ..law import audio
from ..response import probe
from ..response import study as response
from . import study as baseline

ROOT = Path(__file__).resolve().parent
PLAN = ROOT / "sensitivity-plan.md"
RATE = compare.RATE
MODELS = (*response.USUAL, "self", "work", "graded")
BANDS = compare.BANDS
V = (12, 56, 111)
PAIRS = ((12, 111), (12, 56), (56, 111))
NAMES = ("fixed", "base", "q06", "q24", "peak", "independent")
FIELDS = ("strike", "level", "bright", "attack")
LIMITS = np.array([0.50, 0.10, 0.10])
require = compare.require


def intervals(pressure, power, rate, reference):
    """Two windows. The 180 ms start can be independent of the short one."""
    short, long, stop = [round(rate * t) for t in (0.02, 0.18, 0.5)]
    require(pressure.shape == power.shape and len(power) >= stop and pressure.max() > 0, "Missing signal")
    sums = np.r_[0.0, np.cumsum(power[:stop])]

    def best(width):
        return int(np.argmax(sums[width:] - sums[:-width]))

    def both(i):
        return i, i + short

    points = [both(int(np.argmax(pressure >= x * pressure.max()))) for x in (0.12, 0.06, 0.24)]
    return (both(round(reference * rate)), *points, both(best(short)), (best(short), best(long)))


def extract(signal, rate, prior):
    y = baseline.common.highpass(rate, signal)
    p = np.abs(y).max(axis=1)
    power = (y * y).mean(axis=1)
    pos = intervals(p, power, rate, prior["start"])
    attacks = {}
    bodies = {}
    rows = []
    db = baseline.fs.db
    for i, j in pos:
        if i not in attacks:
            n = round(0.02 * rate)
            require(0 <= i and i + n <= len(power), "Incomplete first 20 ms")
            attacks[i] = db(power[i : i + n].mean())
        if j not in bodies:
            n = round(0.18 * rate)
            require(0 <= j and j + n <= len(power), "Incomplete 180 ms")
            _, fraction, _ = baseline.fs.frame(y[j : j + n], rate)
            bodies[j] = (db(power[j : j + n].mean()), db(fraction[5:, :2].sum()))
        s = attacks[i]
        body, bright = bodies[j]
        rows.append([s, body, bright, s - body])
    a = np.asarray(rows)
    expected = [prior["attack"] + prior["level"], prior["level"], prior["bright"], prior["attack"]]
    np.testing.assert_allclose(a[0], expected, atol=1e-9, rtol=0)
    require(a.shape == (len(NAMES), len(FIELDS)) and np.isfinite(a).all(), "Nonfinite measurement")
    return a


def played(bank, k, v, reference):
    target = bank.instance()
    target.reset()
    short = round(RATE * 0.62)
    signal = np.concatenate(
        (schedule(target, short, [Event.on(0, k, v)]), schedule(target, 3 * RATE - short, []))
    )
    require(sha256(signal.tobytes()).hexdigest() == reference["hash"], "Unmatched PCM")
    return extract(signal.astype(float), RATE, reference)


def duplicates(row, prior):
    return all(row[k] == prior[k] for k in ("id", "sha", "v", "key", "t", "set", "real", "control"))


class Replay:
    def __init__(self, root, law, history):
        self.root = root
        self.law = law
        self.history = history
        start, end, _, r = response.read(root, history)
        files, ids = audio.cohort(law / "engines")
        _, tag, l = compare.load(law / "audio", "R40c", audio.models.PLAN, ids)
        require(
            len(r) == len(l) == 970 and all(duplicates(a, b) for a, b in zip(r, l, strict=True)),
            "Changed control",
        )
        self.rows = {(a["key"], a["v"]): (a, b) for a, b in zip(r, l, strict=True) if a["set"] == "b1"}
        paths, _ = probe.identity(root / "engines")
        self.control = Batch(paths["control"], backend="avx2")
        self.hook = probe.Probe(paths["probe"])
        self.extra = {name: Batch(lib, backend="avx2") for name, lib in files.items()}
        keys = sorted(self.rows)
        require(len(keys) == 880 and self.control.descriptor == start["abi"], "Cohort or engine mismatch")
        self.words = {name: rec["rows"] for name, rec in [("R42", end), ("R40c", tag)]}
        self.events = sorted((k, v, path) for _, k, v, path, _ in baseline.fs.entries("b1") if v in V)
        require(
            [(k, v) for k, v, _ in self.events] == [(k, v) for k in range(21, 109) for v in V],
            "Changed B1 levels",
        )

    def one(self, event):
        k, v, path = event
        r, l = self.rows[k, v]
        require(r["t"] == 0 and ledger.digest(path) == r["sha"], "Changed recording")
        rate, source = baseline.fs.read(path, seconds=3)
        real = extract(source, rate, r["real"])
        require(np.array_equal(real[0], real[1]), "Own starting point changed")
        t = r["request"]
        banks = {
            "control": self.control,
            "speed": probe.Instrument(self.hook, v, v, t["near"]),
            "command": probe.Instrument(self.hook, v, t["near"], v),
            **{n: probe.SetCommand(self.control, v, value) for n, value in t.items()},
        }
        signals = {name: played(bank, k, v, r[name]) for name, bank in banks.items()}
        additional = {name: played(bank, k, v, l[name]) for name, bank in self.extra.items()}
        require(np.array_equal(additional.pop("control"), signals["control"]), "Separate control changed")
        signals.update(additional)
        require(set(signals) == set(MODELS), "Mismatched instruments")
        return np.stack([real] + [signals[n] for n in MODELS])


def setup(root, law, history):
    sources = [
        __file__,
        baseline.__file__,
        PLAN,
        compare.__file__,
        probe.__file__,
        response.__file__,
        audio.__file__,
        baseline.common.__file__,
        baseline.fs.__file__,
        ROOT / "summary.json",
    ]
    return {
        "scripts": {Path(p).resolve().relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in sources},
        "hashes": {
            k: ledger.digest(f)
            for k, f in [
                ("R42", root / "render/finish.json"),
                ("R37d", history / "rows.jsonl"),
                ("R40c", law / "audio/finish.json"),
            ]
        },
    }


def run(job, root, law, history, workers):
    require(__debug__, "Enable integrity checks")
    begin = time.monotonic()
    recipe = setup(root, law, history)
    renderer = Replay(root, law, history)
    job.mkdir(parents=True)
    ledger.write_new(
        job / "start.json",
        {
            "setup": recipe,
            "revision": ledger.git("rev-parse", "HEAD"),
            "models": MODELS,
            "detectors": NAMES,
            "v": V,
            "fields": FIELDS,
            "rows": renderer.words,
            "threads": workers,
            "started": ledger.timestamp(),
            "host": ledger.environment(),
        },
    )
    values = []
    with ThreadPoolExecutor(workers) as pool:
        for i, x in enumerate(pool.map(renderer.one, renderer.events)):
            values.append(x)
            if (i + 1) % 33 == 0:
                print(i + 1, flush=True)
    require(
        setup(root, law, history) == recipe and Replay(root, law, history).words == renderer.words,
        "Input changed during trial",
    )
    data = np.stack(values).reshape(88, len(V), 1 + len(MODELS), len(NAMES), len(FIELDS))
    original = json.loads((ROOT / "summary.json").read_bytes())
    for band, (lo, hi) in baseline.BANDS.items():
        tests = original[band]["cases"]
        group = data[lo - 21 : hi - 20]
        width = group[:, -1, :2, :, :2] - group[:, 0, :2, :, :2]
        for j, key in enumerate(NAMES[1:], 1):
            for i, tag in enumerate(("real", "model")):
                np.testing.assert_allclose(
                    np.median(width[:, i, j], axis=0).round(5), tests[key][tag], atol=0, rtol=0
                )
    with (job / "windows.npy").open("xb") as f:
        np.save(f, data, allow_pickle=False)
    ledger.write_new(
        job / "finish.json",
        {
            "seconds": time.monotonic() - begin,
            "words": canonical(data.shape),
            "files": {n: ledger.digest(job / n) for n in ("start.json", "windows.npy")},
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("job", "root", "law", "history"):
        p.add_argument(arg, type=Path)
    p.add_argument("--workers", type=int, default=2, choices=range(1, 5))
    a = p.parse_args()
    run(a.job, a.root, a.law, a.history, a.workers)
