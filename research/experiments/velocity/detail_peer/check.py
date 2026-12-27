"""Independent R44c development check. Reads two measurement files, writes only stdout."""

import json
from hashlib import sha256
from math import log10
from pathlib import Path
from statistics import median as med

ROOT = Path(__file__).resolve().parents[4] / "artifacts/rd07/weak-detail44/full1"
NAMES = ("real", "control", "edge", "curve", "joint")
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108)}
METRICS = "pitch decline total selected residual persistent blind harmonic fade".split()


def value(item, metric):
    if metric in ("pitch", "decline"):
        return item[metric]
    b = item["band"]
    x = b["total"][2] / b["total"][0] if metric == "fade" else b[metric]
    p = x[0] if isinstance(x, list) else x
    return 10 * log10(p) if p > 0 else None


def compare(data, ref, column=0):
    # Scalar per key. Missing either endpoint excludes that source for this key.
    assert [sum(x is not None for x in series) for series in zip(*data)] == ref["available"]
    common = [row for row in data if None not in row]
    assert len(common) == ref["common"]
    if not common:
        return {}
    out = {}
    for j, name in enumerate(NAMES[1:]):
        signed = [row[j + 1] - row[0] for row in common]
        err = list(map(abs, signed))
        if not j:
            baseline = err
        delta = [a - b for a, b in zip(err, baseline)]
        out[name] = dict(absolute=med(err), signed=med(signed), paired=med(delta),
                         change=med(err) - med(baseline), worse=sum(x > 1e-8 for x in delta),
                         closer=sum(x < -1e-8 for x in delta))
        for field, result in out[name].items():
            assert abs(result - ref[field][j][column]) < 1e-8, (name, field, result)
    return out


def spans(pairs, a, b, i):
    def one(r, n):
        return r[n]["level"][a if n == "real" else b][i]

    return [[one(h, n) - one(l, n) for n in NAMES] for l, h in pairs]


def sensitivity(pairs, band, windows, ref):
    cases = [("fixed", "fixed")] + [(a, b) for w in windows for a, b in
                                    [(w, "fixed"), ("fixed", w), (w, w)]]
    assert sorted(l["key"] for l, h in pairs) == sorted(ref["keys"])
    for m in ("pitch", "decline"):
        compare([[None if None in (l[n][m], h[n][m]) else h[n][m] - l[n][m]
                  for n in NAMES] for l, h in pairs], ref[m])
    for i, label in enumerate(("attack", "body", "bright")):
        limit = .50 if i == 0 and band == "high" else .10
        stats = {}
        for a, b in cases:
            k = a + "/" + b
            stats[k] = compare(spans(pairs, a, b, i), ref["windows"][k], i)
        for j, n in enumerate(NAMES[2:], 1):
            x = [v[n]["change"] for v in stats.values()]
            flags = [k for k, v in stats.items() if
                     (v[n]["change"] > limit) != ref["windows"][k]["over"][j][i]]
            if flags:
                print("threshold mismatch", band, label, n, *flags)
            if n == "edge":
                continue
            z = stats["fixed/fixed"][n]
            raw = spans(pairs, "fixed", "fixed", i)
            def omit(k, idx):
                return med(abs(r[idx] - r[0]) for t, r in enumerate(raw) if k != t)
            loo = [omit(k, j + 1) - omit(k, 1) for k in range(len(raw))]
            print(f"{band} {label} {n} fixed {x[0]:+.4f} paired {z['paired']:+.4f}"
                  f" worse {z['worse']}/{len(raw)} LOO [{min(loo):+.4f},{max(loo):+.4f}]"
                  f" windows [{min(x):+.5f},{max(x):+.5f}] over {sum(v > limit for v in x)}")


def tone(high, ref=None):
    for n in NAMES:
        z = [r[n] for r in high]
        if ref:
            assert sum(x["tone"]["fallback"] for x in z) == ref[n]["nominal"]
        for i, threshold in enumerate(("0.01", "0.04")):
            hits = [(x, x["tone"]["onsets"][i]) for x in z if x["tone"]["onsets"][i] is not None]
            early = [x["tone"]["early"][i] for x, t in hits if t - x["time"]["fixed"] >= .020]
            if ref:
                v = ref[n][threshold]
                assert len(z) - len(hits) == v["missing"]
                if early:
                    assert abs(med(early) - v["prior_relative_db"]) < 1e-8
            if early:
                print(n, threshold, "early dB", round(med(early), 3))
            for w in z[0]["time"]:
                dt = [1000 * (t - x["time"][w]) for x, t in hits]
                if ref and w == "fixed":
                    assert sum(y >= 20 for y in dt) == len(v["late_20"])
                    assert abs(med(dt) - v["offset_ms"]) < 1e-8
                if n == "real":
                    print(threshold, w, f"{med(dt):+.2f} ms late {sum(y >= 20 for y in dt)}/{len(dt)}")


def spectrum(group, ref, show):
    assert len(group) == ref["n"]
    for m in METRICS:
        a = [[value(r[n], m) for n in NAMES] for r in group]
        result = compare(a, ref[m])
        if show:
            print(m, ref[m]["available"], ref[m]["common"],
                  "joint signed/change", *(round(result["joint"][k], 4) for k in ("signed", "change")))
    if show:
        keep = [r for r in group if all(r[n]["band"]["persistent"] > 0 for n in NAMES)]
        for m in ("persistent", "blind", "residual", "total"):
            gaps = [value(r["joint"], m) - value(r["real"], m) for r in keep]
            print(m, "on persistent subset", len(keep), round(med(gaps), 4))
        for m in ("selected", "persistent", "blind"):
            # Include all rows for detected power fraction only. No zero dB imputation.
            fractions = []
            for n in NAMES:
                bands = [r[n]["band"] for r in group]
                powers = [b[m][0] if m == "selected" else b[m] for b in bands]
                fractions.append(round(100 * med(p / b["total"][0] for p, b in zip(powers, bands)), 2))
            print(m, "fraction %", fractions)


def main():
    if not __debug__:
        raise RuntimeError("Use Python without -O")
    data = (ROOT / "rows.jsonl").read_bytes()
    assert sha256(data).hexdigest() == "11c3329968a909d0888ea58e120739b999d2d4aa93ffe5c7bc781eb2a5d9cefa"
    rows = list(map(json.loads, data.splitlines()))
    summary = json.loads((ROOT / "summary.json").read_bytes())
    assert len(rows) == len({r["id"] for r in rows}) == 970 and list(NAMES) == summary["sources"]
    for r in rows:
        if r["v"] >= 32:
            assert len(set(r["pcm"].values())) == 1 and all(r[n] == r["control"] for n in NAMES[2:])
        for n in NAMES:
            b = r[n]["band"]
            assert all(abs(t - s - u) < 1e-12 for t, s, u in zip(b["total"], b["selected"], b["residual"]))
    for g, levels, windows in (("b1", (12, 23, 34, 56, 111), "base q06 q24 peak independent"),
                              ("maps", ("P", "M", "F"), "midi q06 q12 q24 peak")):
        src = [r for r in rows if r["set"] == g]
        group = {v: [r for r in src if r.get("dyn", r["v"]) == v] for v in levels}
        pairs = [(l, h) for l in group[levels[0]] for h in group[levels[-1]]
                 if l["key"] == h["key"] and l.get("ped") == h.get("ped")]
        assert len(pairs) == (88 if g == "b1" else 20)
        print(g, "span pitch coverage", sum(None not in (l["real"]["pitch"], h["real"]["pitch"])
                                            for l, h in pairs))
        for w in ["fixed", *windows.split()]:
            delta = [l["curve"]["level"][w][1] - l["control"]["level"][w][1] for l, h in pairs]
            print(g, w, "curve body dB", round(med(delta), 4), "raised", sum(x > 0 for x in delta))
        if g == "maps":
            print("P matched fixed early", sum(l["real"]["time"]["fixed"] <= l["t"] - .020 for l, h in pairs))
            print("P matched tone")
            tone([l for l, h in pairs if l["key"] >= 76])
        print(g, "max joint pitch shift", max(abs(l["joint"]["pitch"] - l["control"]["pitch"]) for l, h in pairs))
        print("max |total - bright|", max(abs(value(l[n], "total") - l[n]["level"]["fixed"][2])
                                          for l, h in pairs for n in NAMES))
        for band, (lo, hi) in BANDS.items():
            p = [(l, h) for l, h in pairs if lo <= l["key"] <= hi]
            sensitivity(p, band, windows.split(), summary[g]["paired"][band])
            for v in levels:
                a = [r for r in group[v] if lo <= r["key"] <= hi]
                sub = summary[g]["single"][str(v)]
                if band == "high":
                    print(g, v, "tone")
                    tone(a, summary[g]["tone"][str(v)])
                spectrum(a, sub[band], v == 12)
                if v == "P":
                    spectrum([l for l, h in p], sub[band + "_matched"], True)
    print("970 rows checked")


if __name__ == "__main__":
    main()
