"""Read R44a development records only. No project imports, rendering or file writes."""

import json
from hashlib import sha256
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[5] / "artifacts/rd07/factors44/full1"
LABELS = [f"m{i:02}" for i in range(16)]
BITS = (1, 2, 4, 8)
PAIRS = ((1, 2), (1, 4), (2, 4), (1, 8), (2, 8), (4, 8))
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108)}


def records():
    start = (ROOT / "render/start.json").read_bytes()
    end = json.loads((ROOT / "render/finish.json").read_bytes())
    raw = (ROOT / "render/rows.jsonl").read_bytes()
    assert sha256(raw).hexdigest() == end["rows"] == "34a8d139bdcd5fdd958ea1649f2eb95d07e848bc974ff074ad85a620a2ec141d"
    assert sha256(start).hexdigest() == end["start"]
    plan = json.loads(start)["plan"]
    recipe = json.dumps(plan, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    assert sha256(recipe.encode()).hexdigest() == end["recipe"]
    assert plan["id"] == "R44a" and plan["split"] == "development"
    assert plan["factors"] == list("VHCT") and plan["labels"] == LABELS
    assert plan["instrument"]["source"]["commit"].startswith("3433956")
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == end["count"] == len({r["sha"] for r in rows}) == 970
    assert {r["set"] for r in rows} == {"maps", "b1"}
    distinct = unchanged = 0
    for r in rows:
        p, seen = r["parameters"], {}
        assert set(p) == set(LABELS) and 1 <= r["near"] <= 127
        for i, name in enumerate(LABELS):
            v = p["m03" if i & 1 else "m00"]["velocity_m_s"]
            k = p[("m00", "m03", "m12", "m15")[(i & 6) // 2]]["K"]
            t = p["m12" if i & 8 else "m00"]["tint"]
            pressure = p["m12" if i & 4 else "m00"]["pressure"]
            assert p[name] == dict(velocity_m_s=v, pressure=pressure, K=k, tint=t)
            # At soft=0 even different pressure traces may coincide acoustically.
            assert seen.setdefault((v, k, t), r[name]) == r[name]
        if r["near"] == r["v"]:
            assert len(seen) == 1 and all(x == p["m00"] for x in p.values())
            unchanged += 1
        distinct += len(seen)
    print("rows, unchanged commands, distinct within-row settings", len(rows), unchanged, distinct)
    saved = (ROOT / "summary.json").read_bytes()
    assert saved == (ROOT / "second.json").read_bytes()
    report = json.loads(saved)
    assert report["start"] == json.loads(start) and report["finish"] == end
    assert report["order"] == "VH VC HC VT HT CT".split()
    assert report["fields"] == "level bright center attack strike".split()
    return rows, report["data"]


def verify(actual, target):
    if np.issubdtype(actual.dtype, np.floating):
        np.testing.assert_allclose(actual, target, atol=5.001e-7, rtol=0, equal_nan=False)
    else:
        np.testing.assert_array_equal(actual, target)


def effects(x, ref):
    # Coalition weights |S|! (3-|S|)! instead of enumerating permutations.
    shares = []
    for b in BITS:
        terms = [(x[m + b] - x[m]) * (6, 2, 2, 6)[m.bit_count()] for m in range(16) if not m & b]
        shares.append(sum(terms) / 24)
    total = x[15] - x[0]
    np.testing.assert_allclose(sum(shares), total, atol=1e-11, rtol=0)
    pairs = []
    for a, b in PAIRS:
        c, d = sorted(set(BITS) - {a, b})
        pairs.append(sum(x[m+a+b] - x[m+b] - x[m+a] + x[m] for m in (0, c, d, c+d)) / 4)
    grouped = x[15] - x[3] - x[12] + x[0]
    for key, arr in dict(single=x[list(BITS)]-x[0], share=np.array(shares), pairs=np.array(pairs),
                         total=total, grouped=grouped).items():
        verify(np.median(arr, axis=-2), ref[key]["median"])
        verify(np.median(abs(arr), axis=-2), ref[key]["magnitude"])
        verify((arr > 0).sum(axis=-2), ref[key]["positive"])
        verify((arr < 0).sum(axis=-2), ref[key]["negative"])
        if key in ("pairs", "grouped"):
            verify((abs(arr[..., [0, 1, 4]]) > .1).sum(axis=-2),
                   ref["above" if key == "pairs" else "above_grouped"])


def primary(e):
    base, full = e[0], e[15]
    additive = e[3] + e[12] - base
    print("mask, median absolute error, closer, worse, sign flips")
    for label, y in [*zip(LABELS, e), ("two groups", additive), ("four singles", sum(e[list(BITS)])-3*base)]:
        print(label, f"{np.median(abs(y)):.6f}", sum(abs(y)<abs(base)), sum(abs(y)>abs(base)), sum(y*base<0))
    for label, y in (("signed", full-additive), ("absolute", abs(full)-abs(e[3])-abs(e[12])+abs(base)),
                     ("full vs additive error", abs(full)-abs(additive))):
        print(label, np.round([np.median(y), np.median(abs(y)), sum(abs(y)>.1), sum(y>0), sum(y<0)], 6))


def check(pairs, ref, main):
    assert len(pairs) == ref["n"] and all(h["v"] > l["v"] for h, l in pairs)

    def vector(q):
        return [q["level"], q["bright"], q["center"], q["attack"], q["attack"]+q["level"], *q["erb"]]

    x = np.array([[[vector(r[m]) for r in pair] for pair in pairs] for m in ["real", *LABELS]])
    assert x.shape == (17, len(pairs), 2, 45) and np.isfinite(x).all()
    width = x[:, :, 0] - x[:, :, 1]
    residual = width[1:] - width[0]
    err = abs(residual[:, :, :5])
    med = np.median(err, axis=1)
    delta = med - med[0]
    verify(np.median(residual[:, :, :5], axis=1), ref["signed"])
    verify(med, ref["absolute"])
    verify(delta, ref["change"])
    verify(delta[:, [0, 1, 4]] > [.1, .1, .5], ref["above"])
    verify(np.median(abs(residual[:, :, 5:]).mean(axis=2), axis=1), ref["erb"])
    for op, name, joint in ((np.less, "closer", "both"), (np.greater, "worse", "both_worse")):
        flags = op(err, err[0])
        verify(flags.sum(axis=1), ref[name])
        verify(flags[:, :, :2].all(axis=2).sum(axis=1), ref[joint])
    for key, y in (("strong", x[1:, :, 0, :5]), ("weak", x[1:, :, 1, :5]),
                   ("span", width[1:, :, :5]), ("error", err)):
        effects(y, ref[key])
    if main:
        assert all(l["near"] == 56 for _, l in pairs)
        print("near range", min(h["near"] for h, _ in pairs), max(h["near"] for h, _ in pairs))
        primary(residual[:, :, 1])


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    rows, data = records()
    for src, n, ends in (("b1", 880, [(111, 56), (111, 12), (56, 12)]), ("maps", 90, [("F", "P")])):
        g = [r for r in rows if r["set"] == src]
        ref = data[src]
        assert len(g) == n == ref["rows"]
        for i, m in enumerate(LABELS):
            assert sum(r[m]["hash"] != r["m00"]["hash"] for r in g) == ref["changed"][i]
            assert max(r[m]["peak"] for r in g) == ref["peak"][i] < .999 and ref["over"][i] == 0
        idx = {(r["key"], r.get("ped"), r.get("dyn", r["v"])): r for r in g}
        assert len(idx) == n
        if src == "b1":
            assert set(idx) == {(k, None, v) for k in range(21, 109) for v in range(12, 112, 11)}
        for hi, lo in ends:
            pairs = [(r, idx[k, p, lo]) for (k, p, v), r in idx.items() if v == hi and (k, p, lo) in idx]
            assert len(pairs) == (88 if src == "b1" else 20)
            for band, (a, b) in BANDS.items():
                check([(h, l) for h, l in pairs if a <= h["key"] <= b],
                      ref["spans"][f"{lo}-{hi}"][band], (hi, lo, band) == (111, 56, "all"))
    print("Verified 4 contrasts x 4 regions")


if __name__ == "__main__":
    main()
