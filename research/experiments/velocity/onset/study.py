"""R43a. B1 grand, existing control only. Run as a module from repository root."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework.render import Batch, Event, schedule

from ..observations import cohort, common, fs

ROOT = fs.ROOT / "artifacts/rd07/response42/full1"
INDEX = "7878a7b041032092e8244d4e5966f505ba6b8e41b4db3696feff23a8470a4569"
ROWS = "15f70153403c945acb18d2a7a7d199c1ca196c1900769c86b7d29c359995e5de"
DLL = "7f1bfd32a45b10c65d4417681f4c2fc5ad18e22be2c5187ac3ab4e44b5f00dc1"
BANDS = {"bass": (21, 44), "mid": (45, 75), "high": (76, 108)}


def measure(x, rate, ref, recording):
    y = common.highpass(rate, x)
    p = abs(y).max(axis=1)
    power = (y * y).mean(axis=1)

    def n(ms):
        return round(ms * rate / 1000)

    def onset(q):
        return int(np.argmax(p >= q * p.max()))

    def windows(i, a=20, b=200):
        assert i + n(b) <= len(power)
        return np.array([power[i : i + n(a)].mean(), power[i + n(a) : i + n(b)].mean()])

    sums = np.r_[0.0, np.cumsum(power[: n(500)])]

    def strongest(ms):
        return int(np.argmax(sums[n(ms) :] - sums[: -n(ms)]))

    origin = onset(0.12)
    base = windows(origin)
    assert origin / rate == ref["start"]
    np.testing.assert_allclose(fs.db(base), [ref["level"] + ref["attack"], ref["level"]], atol=1e-9, rtol=0)
    best = windows(strongest(20))
    j = strongest(180)
    cases = {
        "base": base,
        "q06": windows(onset(0.06)),
        "q24": windows(onset(0.24)),
        "peak": best,
        "independent": np.array([best[0], power[j : j + n(180)].mean()]),
        "narrow": windows(origin, 10, 100),
        "wide": windows(origin, 40, 300),
    }
    snr = None
    if recording:
        bg = power[: n(10)].mean()
        if origin >= n(20) and np.all(base > bg):
            cases["clean"] = base - bg
            snr = fs.db(base) - fs.db(bg)
    else:
        cases["clean"] = base
    floor = min(power[n(i) : n(i + 5)].mean() for i in range(0, 30, 5)) if recording else 0
    if np.all(base > floor) and np.all(cases["independent"] > floor):
        cases["floor"] = base - floor
        cases["floor_peak"] = cases["independent"] - floor
    flags = [strongest(20) - origin >= n(20), onset(0.24) - origin >= n(20)]
    return {k: fs.db(v) for k, v in cases.items()}, snr, flags


def collect():
    if not __debug__:
        raise RuntimeError("Enable integrity checks")
    files, _ = cohort.archive_index(fs.ROOT / "build-rd-ref/bivib")
    assert cohort.ordered([f["sha256"] for f in files]) == INDEX
    hashes = {(f["key"], f["velocity"]): f["sha256"] for f in files}
    source = ROOT / "render/rows.jsonl"
    assert fs.sha(source) == ROWS
    rows = [json.loads(s) for s in source.read_bytes().splitlines() if s.startswith(b'{"set":"b1",')]
    index = {(r["key"], r["v"]): r for r in rows}
    assert len(rows) == 880 and index.keys() == hashes.keys()
    dll = ROOT / "engines/control/build/Release/atelier_engine.dll"
    assert fs.sha(dll) == DLL
    engine = Batch(dll, backend="avx2").instance()
    values, noise, flags = {}, {}, {}
    for _, k, v, path, _ in fs.entries("b1"):
        if v not in (12, 111):
            continue
        row = index[k, v]
        assert fs.sha(path) == row["sha"] == hashes[k, v]
        r, x = fs.read(path, seconds=3)
        real, snr, a_flags = measure(x, r, row["real"], True)
        engine.reset()
        first = schedule(engine, 29760, [Event.on(0, k, v)])
        z = np.concatenate([first, schedule(engine, 144000 - 29760, [])])
        assert sha256(z.tobytes()).hexdigest() == row["control"]["hash"]
        model, _, b_flags = measure(z.astype(float), 48000, row["control"], False)
        flags[k, v] = [a_flags, b_flags]
        values[k, v] = {name: np.stack([a, model[name]]) for name, a in real.items()}
        if v == 12:
            noise[k] = snr
    assert len(values) == 176
    return values, noise, flags


def aggregate(values, noise, flags):
    def fmt(x):
        return np.round(x, 5).tolist()

    def med(x):
        return fmt(np.median(x, axis=0))

    out = {}
    for band, (lo, hi) in BANDS.items():
        keys = list(range(lo, hi + 1))
        valid = [k for k in keys if all("clean" in values[k, v] for v in (12, 111))]
        snr = np.array([noise[k] for k in valid])
        block = out[band] = {"n": len(keys), "usable": len(valid), "cases": {}}
        if valid:
            block.update(weak_snr_min=fmt(snr.min(axis=0)), weak_snr_median=med(snr))
        extra = [k for k in keys if all("floor" in values[k, v] for v in (12, 111))]
        block["extra_n"] = len(extra)
        block["early"] = {v: np.sum([flags[k, v] for k in keys], axis=0).tolist() for v in (12, 111)}
        for name in (
            "base",
            "q06",
            "q24",
            "peak",
            "independent",
            "narrow",
            "wide",
            "matched",
            "clean",
            "extra_base",
            "floor",
            "extra_peak",
            "floor_peak",
        ):
            cohort_keys = valid if name in ("matched", "clean") else keys
            if name.startswith(("extra", "floor")):
                cohort_keys = extra
            if not cohort_keys:
                continue
            field = {"matched": "base", "extra_base": "base", "extra_peak": "independent"}.get(name, name)
            widths = np.array([values[k, 111][field] - values[k, 12][field] for k in cohort_keys])
            diff = widths[:, 1] - widths[:, 0]
            err = np.column_stack([diff, diff[:, 0] - diff[:, 1]])
            block["cases"][name] = {
                "real": med(widths[:, 0]),
                "model": med(widths[:, 1]),
                "gap": med(err),
                "positive": (err > 0).sum(axis=0).tolist(),
            }
    return out


if __name__ == "__main__":
    report = aggregate(*collect())
    target = Path(__file__).with_name("summary.json")
    # JSON changes velocity keys (12, 111) from integers to strings.
    if json.loads(json.dumps(report, allow_nan=False)) != json.loads(target.read_bytes()):
        raise ValueError("Mismatched R43a aggregate")
    print("Verified 176 strikes against the pinned control and R43a summary")
