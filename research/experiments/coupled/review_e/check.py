"""One-thread independent check, no application modules imported."""

import os

if not __debug__:
    raise RuntimeError("Enable independent numerical assertions")
for key in ("MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[key] = "1"

import hashlib
import json
import math
from pathlib import Path

import numpy as np

root = Path("artifacts/rd07")
e = root / "r38e/full1"
g = root / "r38g/full1"
audit = json.loads((e / "audit.json").read_bytes())
static = json.loads((g / "static.json").read_bytes())


def coeff():
    values = []
    for line in (root / "peer38e/coeff.txt").read_text("ascii").splitlines():
        rate, key, i, n, loss, a, proj, *data = map(float, line.split())
        n = int(n)
        c, s = np.reshape(data, (-1, 2)).T
        masses = proj * np.arctan2(s[:n], c[:n]) / a
        assert masses.min() > 0 and 0 <= n * loss <= 2
        r2 = c * c + s * s
        L = np.eye(n) - loss
        M = L * np.sqrt(masses[:, None] / masses)

        # Right multiplication by individual orthogonal rotations drops out.
        def gain(A):
            return np.linalg.eigvalsh(A @ A.T)[-1]

        values.append([rate, key, i, r2.max(), gain(M), gain(M * np.sqrt(r2[:n])), r2[n:].max()])
    v = np.asarray(values)
    print("blocks", len(v))
    for j, name in enumerate(("radius^2", "weighted L", "weighted LR", "side+aux"), 3):
        print(
            name, "max", v[:, j].max(), "at", v[v[:, j].argmax(), :3], "over 1+1e-14", sum(v[:, j] > 1 + 1e-14)
        )
    # Sign control, a lossless one-mode update measured about its forced equilibrium.
    c, s = math.cos(0.3), math.sin(0.3)
    for sign in (1, -1):
        x, v, b, F = 2.0, 3.0, 0.4, 5.0
        y, w = c * x + s * v + (1 - c) * b * F, c * v - s * x + sign * s * b * F
        discrepancy = (y * y + w * w - x * x - v * v) / 2 - F * b * (y - x)
        print("velocity forcing sign", sign, "energy discrepancy", discrepancy)
        assert (abs(discrepancy) < 1e-12) == (sign == 1)


def read(path):
    with path.open(encoding="ascii", newline="") as fp:
        return np.genfromtxt(fp, delimiter=",", names=True)


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def check(name):
    here = e / "probes" / name
    ref = root / "r38/dynamic" / ("A" + name[1])
    manifest = next(x for x in audit["inputs"]["runs"] if x["name"] == ref.name)
    for filename, h in manifest["sha256"].items():
        assert digest(ref.parent / filename).hex() == h
    for ext in (".f64", ".csv"):
        assert digest(here / ("sse2" + ext)) == digest(here / ("avx2" + ext))
        if name[0] == "H":
            for w in ("avx2", "sse2"):
                assert digest(here / (w + ext)) == digest(g / "static" / name / (w + ext))
            if ext == ".f64":
                assert digest(here / ("sse2" + ext)) == digest(here.parent / ("D" + name[1]) / ("sse2" + ext))
    row, old = read(here / "sse2.csv"), read(ref.with_suffix(".csv"))
    assert len(row) == len(old) == 3432
    for k in [
        "rate",
        "key",
        "vel",
        "soft",
        "bright",
        "frames",
        "dt",
        "mass",
        "speed",
        "K",
        "power",
        "alpha",
        "initial",
    ]:
        assert np.array_equal(row[k], old[k])
    a, b = np.fromfile(here / "sse2.f64", "<f8"), np.fromfile(ref.with_suffix(".f64"), "<f8")
    assert len(a) == len(b) == sum(row["frames"]) and np.isfinite(a).all() and 0 <= a.min() <= a.max() < 950
    offsets = np.cumsum(np.r_[0, row["frames"].astype(int)])

    def areas(f):
        return np.add.reduceat(f, offsets[:-1])

    rel = areas(abs(a - b)) / areas(b)
    impulse = areas(a) * row["dt"]
    bounce = impulse / (row["mass"] * row["speed"]) - 1
    assert max(abs(bounce - row["bounce"])) < 1e-11 and max(abs(bounce - old["bounce"])) <= 0.01
    assert max(abs(1 - bounce**2 - row["wire_work"] - row["felt_work"])) < 1e-10
    for r, i, j in zip(row, offsets[:-1], offsets[1:], strict=True):
        positive = np.nonzero(a[i:j])[0]
        assert (positive[0], positive[-1], 1 + sum(np.diff(positive) > 1)) == (
            r["first"],
            r["last"],
            r["contacts"],
        )
        assert positive[-1] < r["active"]
    limits = {
        "actual": 2e-5,
        "residual": 2e-5,
        "rounded": 2e-5,
        "gap": 0,
        "projection": 1e-12,
        "dx": 1e-12,
        "limited": 0,
    }
    limits.update(
        {
            k: 1e-8
            for k in ["wire_error", "felt_error", "hammer_error", "work_error", "rise", "step", "switch_energy"]
        }
    )
    assert audit["gates"] == {k: v for k, v in limits.items() if k != "switch_energy"}
    bad = (row["contacts"] != old["contacts"]) | (old["last"] >= row["active"])
    for k, v in limits.items():
        assert np.isfinite(row[k]).all()
        bad |= row[k] > v
    for w in ("avx2", "sse2"):
        summary = audit["methods"][name]["widths"][w]["all"]
        assert bad.sum() == summary["combined"] and summary["pass"] == bool(not bad.any())
    assert np.percentile(rel, 95) <= 0.001 and rel.max() <= 0.01
    print(
        name,
        "failed",
        sum(bad),
        "L1 p95/max",
        *np.percentile(rel, [95, 100]),
        "actual",
        max(row["actual"]),
        "work",
        max(row["work_error"]),
        "last-active max",
        max(row["last"] - row["active"]),
    )
    if name[0] == "H":
        hand(name, row)


def hand(name, rows):
    folder = g / "static" / name
    assert digest(folder / "sse2.switch") == digest(folder / "avx2.switch")
    raw = np.fromfile(folder / "sse2.switch", "<f8")
    cursor, states, offsets, hits = 0, [], [0], []
    for j, r in enumerate(rows):
        if r["active"] == r["frames"]:
            assert r["handoff"] == -1
            continue
        index, t, e0, n = raw[cursor : cursor + 4]
        assert index == j and e0 == r["initial"] and t == r["active"] == r["handoff"] and n == int(n) > 0
        hits.append(j)
        cursor += 4
        states.append(raw[cursor : cursor + 4 * int(n)].reshape(-1, 4))
        offsets.append(offsets[-1] + int(n))
        cursor += 4 * int(n)
    assert cursor == len(raw)
    x, v, m, proj = np.concatenate(states).T
    assert m.min() > 0

    def brackets(z):
        near = z.astype("f")
        lo = np.nextafter(near, np.float32(-np.inf), where=near > z, out=near.copy())
        hi = np.nextafter(near, np.float32(np.inf), where=near < z, out=near.copy())
        return near.astype(float), np.where(z < 0, hi, lo).astype(float), np.where(z < 0, lo, hi).astype(float)

    a, l, h = brackets(x)
    b, d, u = brackets(v)

    # Separation of high/low parts of each double for stable square differences.
    def change(z, q):
        near = z.astype("f").astype(float)
        t = z - near
        return (q * q - near * near) - t * (2 * near + t)

    xx = np.stack([l, l, h, h])
    vv = np.stack([d, u, d, u])
    energy = change(x, xx) + change(v, vv)
    assert (energy[0] <= 0).all()
    dist = (xx - x) ** 2 + (vv - v) ** 2

    def pick(score):
        idx = np.argmin(np.where(energy > 0, np.inf, score), axis=0), np.arange(len(x))
        return xx[idx], vv[idx]

    def total(z):
        return np.add.reduceat(z, offsets[:-1])

    e0 = rows["initial"][hits]
    for label, (q, w) in {"N": (a, b), "T": (l, d), "P": pick(dist), "R": pick(-energy)}.items():
        delta = total(0.5 * m * (change(x, q) + change(v, w))) / e0
        move = total(proj * (q - x))
        theta = np.arctan2(w, q) - np.arctan2(v, x)
        tang = np.sqrt(total(0.5 * m * (q * q + w * w) * np.sin(theta) ** 2) / e0)
        state = np.sqrt(total(0.5 * m * ((q - x) ** 2 + (w - v) ** 2)) / e0)
        if label == "N":
            assert max(abs(rows["switch_energy"][hits] - delta)) < 1e-13
            assert max(abs(rows["switch_x"][hits] - move)) < 1e-16
        else:
            assert delta.max() <= 0
        counts = tuple(map(int, ((delta > 1e-8).sum(), (abs(delta) > 1e-8).sum(), (abs(move) > 1e-12).sum())))
        for width in ("sse2", "avx2"):
            item = static["results"][name]["widths"][width]["single"]["methods"][label]
            assert counts == tuple(item[k] for k in ("gain", "departure", "moved"))
            for key, z in {"energy": delta, "position": move, "tangent": tang, "state": state}.items():
                sm = item["metrics"][key]
                assert np.allclose(
                    np.percentile(z, [0, 50, 95, 100]),
                    [sm[k] for k in ("min", "median", "p95", "max")],
                    rtol=1e-6,
                    atol=1e-18,
                )
        print(
            name,
            label,
            len(hits),
            len(m),
            counts,
            "phase p95",
            np.percentile(tang, 95),
            "energy min/max",
            min(delta),
            max(delta),
        )


if __name__ == "__main__":
    coeff()
    for method in ("D1", "F1", "M1", "H1", "D3", "F3", "M3", "H3"):
        check(method)
