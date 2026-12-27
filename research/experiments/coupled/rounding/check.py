"""Verify the fixed full1 and dynamic references, then optionally verify local review probes."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from build import MODELS, PACK, WIDTHS, rebuild, sha

IDENTITY = ("rate", "key", "vel", "soft", "bright")
INPUTS = (*IDENTITY, "frames", "speed", "mass", "dt", "K", "power", "alpha", "initial")
EXPECTED = PACK / "expected.json"


def engine_hash(engine):
    digest = hashlib.sha256()
    for file in sorted(p for p in engine.rglob("*") if p.is_file()):
        digest.update(file.relative_to(engine).as_posix().encode() + b"\0")
        digest.update(bytes.fromhex(sha(file)))
    return digest.hexdigest()


def originals(base, instrument):
    audit = json.loads((base / "audit.json").read_bytes())
    hashes = {"probe": sha(instrument / "probe.cpp"), "audit": sha(base / "audit.json")}
    for m in MODELS:
        source = base / "engines" / m / "source/engine"
        hashes[m] = engine_hash(source)
        native = audit["summary"][m]["native"]
        assert native["code"]["probe.cpp"] == hashes["probe"]
        assert sha(base / "probes" / m / "grid.txt") == native["grid"]
        for width in WIDTHS:
            for filename, expected in native["data"][width]["sha256"].items():
                assert expected == sha(base / "probes" / m / filename), filename
        result = next(r for r in audit["reference"]["runs"] if r["name"] == m)
        for filename, expected in result["sha256"].items():
            assert expected == sha(base.parent / "dynamic" / filename), filename
    return audit, hashes


def read_data(folder, name):
    csv = folder / f"{name}.csv"
    raw = folder / f"{name}.f64"
    d = np.genfromtxt(csv, names=True, delimiter=",")
    f = np.memmap(raw, mode="r", dtype="<f8")
    assert len(d) == 3432 and np.isfinite(d.view("f8")).all()
    assert np.isfinite(f).all() and 0 <= f.min() <= f.max() <= 950
    assert len(f) == d["frames"].sum()
    return d, f


def integral_errors(a, h, b, j):
    t = np.arange(len(a) + 1) * h
    u = np.arange(len(b) + 1) * j
    edges = np.union1d(t, u)
    left = np.r_[a, 0.][t.searchsorted(edges[:-1], side="right") - 1]
    right = np.r_[b, 0.][u.searchsorted(edges[:-1], side="right") - 1]
    area = b.sum() * j
    exact = (abs(left - right) * np.diff(edges)).sum() / area
    q = np.interp(t, u, np.r_[0., b.cumsum() * j])
    averaged = (np.abs(a * h - np.diff(q)).sum() + abs(area - q[-1])) / area
    assert exact >= averaged - 1e-12
    return exact, averaged


def convergence(d, f):
    stops = np.cumsum(d["frames"]).astype(int)
    starts = stops - d["frames"].astype(int)
    lookup = {tuple(row[k] for k in IDENTITY): i for i, row in enumerate(d)}
    fine = [k for k in lookup if k[0] == 192000]
    assert len(fine) == 66 and len(lookup) == len(d)
    results = {}
    for rate in (44100, 48000, 88200, 96000):
        pairs = []
        for key in fine:
            i, j = lookup[rate, *key[1:]], lookup[key]
            a, b = f[starts[i]:stops[i]], f[starts[j]:stops[j]]
            pairs.append((*integral_errors(a, d[i]["dt"], b, d[j]["dt"]),
                          abs(d[i]["force"] / d[j]["force"] - 1),
                          abs(d[i]["impulse"] / d[j]["impulse"] - 1),
                          abs(d[i]["bounce"] - d[j]["bounce"])))
        results[str(rate)] = dict(zip(("exact", "averaged", "peak", "impulse", "bounce"),
                                      np.quantile(pairs, .95, axis=0).tolist()))
    return results


def summarize(pair, reference, gates):
    d, f = pair
    ref, fine = reference
    for field in INPUTS:
        assert np.array_equal(d[field], ref[field]), field
    start = np.cumsum(d["frames"]).astype(int) - d["frames"].astype(int)
    total = lambda x: np.add.reduceat(x, start)
    assert (np.maximum.reduceat(f, start) == d["force"]).all()
    assert abs(total(f) * d["dt"] - d["impulse"]).max() < 1.e-11
    assert abs(d["impulse"] / (d["speed"] * d["mass"]) - 1 - d["bounce"]).max() < 1e-10
    assert abs(1 - d["bounce"]**2 - d["wire_work"] - d["felt_work"]).max() < 1e-10
    assert (d["min_cs"] > 0).all() and 1 <= d["iterations"].min() <= d["iterations"].max() <= 12
    assert (d["last"] < d["active"]).all() and (d["active"] <= d["frames"]).all()
    active = f > 0
    indices = np.arange(len(f)) - np.repeat(start, d["frames"].astype(int))
    assert np.array_equal(d["first"], np.minimum.reduceat(np.where(active, indices, len(f)), start))
    assert np.array_equal(d["last"], np.maximum.reduceat(np.where(active, indices, -1), start))
    assert np.array_equal(d["contacts"], total(active & ((indices == 0) | ~np.roll(active, 1))))
    assert np.array_equal(d["limited"], total(f >= 950))
    failed = {k: int((d[k] > bound).sum()) for k, bound in gates.items()}
    extra = ("added_positive", "added_peak", "initial_err", "correction_x", "fixes", "vmax",
             "lossmax", "losstotal", "iterations", "potential")
    fields = {k: d[k] for k in (*gates, *extra) if k in d.dtype.names}
    fields["l1"] = total(abs(f - fine)) / total(fine)
    fields["bounce_abs"] = abs(d["bounce"] - ref["bounce"])
    dx = d["dx"] > gates["dx"]
    at_zero = dx & (f[start + d["dx_at"].astype(int)] == 0)
    worst = d[d["potential"].argmax()]
    return {
        "retired_above_1e_minus_8": int(((d["active"] < d["frames"]) & (d["potential"] > 1.e-8)).sum()),
        "potential_at": [float(worst[k]) for k in (*IDENTITY, "active", "last", "initial")],
        "failed": failed, "n": len(d), "dx_at_zero": int(at_zero.sum()),
        "dx_after_last": int((dx & (d["dx_at"] > d["last"])).sum()),
        "missed": int((ref["last"] >= d["active"]).sum()),
        "changed": int((ref["contacts"] != d["contacts"]).sum()),
        "max": {k: float(v.max()) for k, v in fields.items()},
        "p95": {k: float(np.quantile(v, .95)) for k, v in fields.items()},
        "median": {k: float(np.median(v)) for k, v in fields.items()},
        "vs192_p95": convergence(d, f),
    }


def inspect(base, audit, local=None):
    report = {}
    for m in MODELS:
        ref = read_data(base.parent / "dynamic", m)
        table = {}
        if local is None:
            table["dynamic"] = convergence(*ref)
            probes = [("native", base / "probes" / m)]
        else:
            probes = [("projection", local / "grid1/0" / m),
                      ("grid1", local / "grid1/1" / m),
                      ("grid2", local / "grid2/1" / m)]
        for name, folder in probes:
            hashes = {ext: sha(folder / f"avx2.{ext}") for ext in ("csv", "f64")}
            if name != "projection":
                for ext, expected in hashes.items():
                    assert sha(folder / f"sse2.{ext}") == expected, (name, m, ext)
            summary = summarize(read_data(folder, "avx2"), ref, audit["gates"])
            if name == "native":
                for w in WIDTHS:
                    assert summary["failed"] == audit["summary"][m]["widths"][w]["all"]["violations"]
            summary["hash"] = hashes
            table[name] = summary
            print(m, name, "dx", summary["failed"]["dx"], "actual", summary["failed"]["actual"],
                  "L1 max", summary["max"]["l1"], flush=True)
        report[m] = table
    return report


def phase_scan(data):
    fp = np.float32
    c, s, r = [data[k].astype(fp) for k in ("c", "s", "r")]
    bad = c.astype(float)**2 + s.astype(float)**2 > 1.
    schemes = {"native": (c, s), "down": (np.where(bad, np.nextafter(c, fp(0)), c), s),
               "biased": (c * fp(1 - 2**-22), s * fp(1 - 2**-22))}
    results = {}
    for label, (a, b) in schemes.items():
        worst = np.full(len(r), -np.inf)
        for phase in np.arange(64) * np.pi / 64:
            x, v = fp(np.cos(phase)), fp(np.sin(phase))
            xp = (a * x + b * (r * v)).astype(float)
            vp = (r * (a * (r * v) - b * x)).astype(float)
            den = float(x)**2 + float(v)**2
            worst = np.maximum(worst, (xp*xp + vp*vp) / den - 1)
        q = data["rate"] == 192000
        radius2 = a[q].astype(float)**2 + b[q].astype(float)**2
        results[label] = {"above": int((worst > 1.e-8).sum()), "max": float(worst.max()),
                          "central_db_s_192": float(np.median(10 * 192000 * np.log10(radius2)))}
    return results


def static_summary(folder):
    report = {}
    for name in ("A1", "B1"):
        path = folder / f"{name}.csv"
        data = np.genfromtxt(path, names=True, delimiter=",")
        assert len(data) == 21210 and np.isfinite(data.view("f8")).all()
        y = data["rounded"]
        report[name] = {
            "hash": sha(path), "n": len(data), "max": float(y.max()), "at": list(data[y.argmax()]),
            "above": {str(rate): int((y[data["rate"] == rate] > 1e-8).sum())
                      for rate in (44100, 48000, 88200, 96000, 192000)},
            "static_max": float(abs(data["projected_eq_dx"]).max()),
        }
    report["phase"] = phase_scan(data)
    return report


def main():
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("artifacts/rd07/r38"))
    parser.add_argument("--instrument", type=Path, default=Path("research/experiments/coupled/instrument"))
    choices = parser.add_mutually_exclusive_group()
    choices.add_argument("--local", type=Path)
    choices.add_argument("--rebuild", type=Path)
    args = parser.parse_args()
    base, inst = args.base.resolve() / "full1", args.instrument.resolve()
    expected = json.loads(EXPECTED.read_bytes())
    audit, hashes = originals(base, inst)
    assert expected["hashes"] == hashes, "Original source changed"
    assert expected["original"] == inspect(base, audit), "Original measurements differ"
    if args.rebuild:
        rebuild(args.rebuild.resolve(), base, inst)
    local = args.rebuild or args.local
    if local:
        assert expected["static"] == static_summary(local / "static1"), "Static measurements differ"
        assert expected["review"] == inspect(base, audit, local), "Review measurements differ"
    _, after = originals(base, inst)
    assert after == hashes, "Input changed during review"
    print("Checked references and review" if local else "Checked references only")


if __name__ == "__main__":
    main()
