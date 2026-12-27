"""Reproduce R40a with R37d's verified 970 records and isolated instrument pair."""

import argparse
import ctypes as ct
import json
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.experiments.release import verify as legacy
from research.experiments.velocity import observations as obs
from research.framework import provenance as ledger
from research.framework import variant
from research.framework.render import Batch, schedule

from . import lines, summary

HERE = Path(__file__).resolve().parent
EXPECTED_ROWS = "ee890069f9938e70957dbfef2fb563141fbd41f7924dda07e901df991eb17b47"
require = obs.common.require


def read(path):
    return json.loads(path.read_bytes())


def sources():
    paths = [HERE / name for name in ("plan.md", "lines.py", "probe.py", "summary.py")]
    paths += [Path(p.__file__) for p in (obs, obs.common, obs.m, obs.fs, obs.cohort)]
    paths.append(ledger.ROOT / "research/framework/render.py")
    return {p.relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in paths}


def instruments(prior, identity):
    for tag in ("baseline", "probe"):
        build = prior / tag
        stamp = variant.identity(build)
        require(
            stamp["source"] == identity["source"]
            and stamp["changes"] == (identity["changes"] if tag == "probe" else []),
            "Not the original R37d instrument",
        )
        if tag == "probe":
            require(stamp["patch_sha256"] == identity["patch_sha256"], "Different R37d patch")
        yield variant.verify(build)


def default(x):
    # Preserve the original JSONL encoding of counts (including numpy scalars).
    return x.tolist() if isinstance(x, np.ndarray) else float(x)


def signals(data, previous, base, probe, start, modes):
    a, path, t, events = data
    old = previous[a["id"]]
    assert ledger.digest(path) == old["sha"] and a.get("mid") == old.get("mid")
    assert a.get("expected", old["sha"]) == old["sha"]
    r, x = obs.fs.read(path, seconds=3)

    def checked(x, r, k):
        h = obs.measure(x, r, t, None if k in ["real", "B"] else old["B"]["start"])
        for metric in ("start", "level", "bright"):
            assert abs(h[metric] - old[k][metric]) < 1e-6, (a["id"], k, metric)
        return obs.common.highpass(r, x), r, h["start"]

    yield "real", checked(x, r, "real")
    frames = round((t + 0.62) * 48000)
    events = [e for e in events if e.frame < frames]

    def run(batch, n):
        z = batch.instance()
        z.reset()
        y = schedule(z, frames, events)
        if n > frames:
            y = np.concatenate([y, schedule(z, n - frames, [])])
        return y

    for name in "BAG":
        start(modes.index(name))
        n = 144000 if name == "B" and not t else frames
        y = run(probe, n)
        if name == "B":
            assert np.array_equal(y.view("u4"), run(base, n).view("u4"))
        yield name, checked(y.astype(float), 48000, name)


def one(group, previous, base, probe, start, modes):
    key = group[0][0]["key"]
    f0 = 440 * 2 ** ((key - 69) / 12)
    templates = {}
    rows = []
    for ix, data in enumerate(group):
        a = data[0]
        row = {k: a[k] for k in ["id", "set", "key", "v", "ped", "dyn"] if k in a}
        row["same"] = a.get("ped") == group[0][0].get("ped")
        for name, (x, r, t) in signals(data, previous, base, probe, start, modes):
            c, p, short = lines.prepare(x, r, t)
            blind = lines.persistent(p)
            family = "real" if name == "real" else "B"
            if name == family:
                ref = p[0, 20:16000].sum()
                if ix == 0:
                    templates[family] = (blind, lines.template(blind, p[0], f0))
            anchors, order = templates[family]
            rec = {
                k: lines.band(c, p, short, anchors, order, blind, low, ref)
                for k, low in [("H", 2000), ("U", int(np.ceil(1.5 * f0)))]
            }
            if name == family and (a.get("dyn") == "P" or a["set"] == "b1" and a["v"] == 12):
                rec["inject"] = lines.injection(c, r, ref, key)
            if name == "real" and a["set"] == "maps":
                z = x[round(0.11 * r) : round(0.29 * r)]
                q = lines.power(lines.spectrum(z, r))
                rec["bg"] = q[2000:16000].sum() / ref
            row[name] = rec
        rows.append(row)
    return rows


def verify(out):
    original = read(HERE / "summary.json")
    observed = read(out / "summary.json")
    actual = read(out / "identity.json")
    require(ledger.digest(out / "rows.jsonl") == EXPECTED_ROWS, "Different R40a records")
    require(
        observed.pop("identity") == actual and actual["sources"] == sources(),
        "Source or run identity changed",
    )
    expected = original.pop("identity")
    for field in ("prior", "data"):
        require(actual[field] == expected[field], "Changed R37d population")
    require(
        original == observed and read(HERE / "floor.json") == read(out / "floor.json"),
        "Different R40a results",
    )
    return {
        "rows": 970,
        "sha256": EXPECTED_ROWS,
        "original_binaries": actual["identity"] == expected["identity"],
        "summaries": {name: ledger.digest(out / name) for name in ("summary.json", "floor.json")},
    }


def reproduce(prior, out):
    if not __debug__:
        raise RuntimeError("Enable all archived estimator assertions")
    original = read(HERE / "summary.json")["identity"]
    old = legacy.verify("velocity", prior)
    frozen = read(HERE.parent / "velocity/summary.json")
    require(old["sha256"] == original["prior"], "Changed R37d records")
    previous = {z["id"]: z for z in map(json.loads, (prior / "rows.jsonl").read_bytes().splitlines())}
    cases = list(obs.items())
    require(len(previous) == len(cases) == 970, "Invalid R37d cohort")
    groups = {}
    for data in cases:
        a = data[0]
        row = previous[a["id"]]
        require(all(row[k] == v for k, v in a.items() if k != "expected"), "Changed R37d case")
        groups.setdefault((a["set"], a["key"]), []).append(data)
    for group in groups.values():
        group.sort(
            key=lambda a: 0 if a[0].get("dyn") == "F" or a[0]["set"] == "b1" and a[0]["v"] == 111 else 1
        )
    data = {
        k: sha256(
            "".join(
                previous[a["id"]]["sha"] + a.get("mid", "") for a, _, _, _ in cases if a["set"] == k
            ).encode()
        ).hexdigest()
        for k in ("maps", "b1")
    }
    require(data == original["data"], "Different reference cohort")
    base_path, probe_path = instruments(prior, frozen["identity"])
    base = Batch(base_path, backend="avx2")
    probe = Batch(probe_path, backend="avx2")
    start = ct.CDLL(str(probe_path)).dyn37_start
    start.argtypes = [ct.c_int]
    start.restype = None
    info = {
        "prior": old["sha256"],
        "identity": {"baseline": ledger.digest(base_path), "probe": ledger.digest(probe_path)},
        "sources": sources(),
        "data": data,
    }
    out.mkdir(parents=True, exist_ok=False)
    ledger.write_new(out / "identity.json", info)
    worker = partial(one, previous=previous, base=base, probe=probe, start=start, modes=frozen["modes"])
    with (
        (out / "rows.jsonl").open("x", encoding="utf8", newline="\r\n") as stream,
        ThreadPoolExecutor(2) as pool,
    ):
        for i, rows in enumerate(pool.map(worker, groups.values())):
            for a in rows:
                print(json.dumps(a, default=default, allow_nan=False), file=stream, flush=True)
            if i % 10 == 0:
                print(i + 1, flush=True)
    rows = list(map(json.loads, (out / "rows.jsonl").read_bytes().splitlines()))
    ledger.write_new(out / "summary.json", summary.summary(rows, info))
    ledger.write_new(out / "floor.json", summary.floor(rows, previous))
    result = verify(out)
    ledger.write_new(out / "verified.json", result)
    print(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("prior", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    reproduce(args.prior, args.out)
