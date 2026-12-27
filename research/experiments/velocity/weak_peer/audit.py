"""Independent R44b acoustic check. Only read the pinned development feature file."""

import json
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
from math import isfinite
from pathlib import Path
from statistics import median

SOURCE = Path(__file__).resolve().parents[4] / "artifacts/rd07/weak44/full1/audio/rows.jsonl"
DIGEST = "a4b6c65714a87e61e22e3a281a80271b984f6199329bd4674330c550abfe1f97"
ARMS = ("control", "shift", "edge", "curve", "joint")
BANDS = {"all": (21, 108), "bass": (21, 44), "mid": (45, 75), "high": (76, 108)}


def read():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != DIGEST or not __debug__:
        raise ValueError("Expected full1 development rows and enabled assertions")
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == len({r["id"] for r in rows}) == len({r["sha"] for r in rows}) == 970
    index = {(r["set"], r["key"], r.get("dyn", r["v"])): r for r in rows}
    expected = set(product(["b1"], range(21, 109), range(12, 112, 11)))
    expected.update(product(["maps"], range(21, 109, 3), "PMF"))
    assert set(index) == expected and len(index) == len(rows)
    for r in rows:
        assert r["control"] == r["shift"]
        # The older experiment also logged internal mechanics absent from full1.
        assert all(r["control"][f] == x for f, x in r["old"].items() if f in r["control"])
        if r["set"] == "maps":
            assert r["ped"] in (0, 1)
            assert r["id"] == "MAPS_ISOL_NO_{dyn}_S{ped}_M{key}_ENSTDkCl".format(**r)
        else:
            assert r["id"] == "{key}-{v}".format(**r)
        for arm in ARMS:
            assert r[arm]["start"] == r["old"]["start"]
            assert len(bytes.fromhex(r[arm]["hash"])) == 32
            if r["v"] >= 32 or r[arm]["hash"] == r["control"]["hash"]:
                assert r[arm] == r["control"]
        for arm in ("real", *ARMS):
            assert all(isfinite(x) for x in features(r[arm]) + (r[arm]["own"], r[arm]["peak"]))
    return index


def features(x):
    return x["level"], x["bright"], x["level"] + x["attack"], x["alt"], x["altBright"]


def pairs(index, source, low, high):
    out = {}
    for (s, key, dyn), lo in index.items():
        if s == source and dyn == low:
            hi = index[s, key, high]
            if lo.get("ped") == hi.get("ped"):
                assert hi["v"] > lo["v"]
                out[key] = lo, hi
    assert len(out) == (88 if source == "b1" else 20)
    return out


def span(pair, arm, field):
    lo, hi = pair
    return features(hi[arm])[field] - features(lo[arm])[field]


def errors(group, arm, field):
    return {k: abs(span(p, arm, field) - span(p, "real", field)) for k, p in group.items()}


def delta(control, candidate, omit=()):
    return median(v for k, v in candidate.items() if k not in omit) - median(
        v for k, v in control.items() if k not in omit
    )


def omit_ranges(control, candidate, limit, count):
    trials = [(delta(control, candidate, keys), keys) for keys in combinations(control, count)]
    return min(trials), max(trials), sum(v > limit for v, _ in trials), sum(v < -0.5 for v, _ in trials)


def primary(group, arm):
    changes = []
    for j, limit in enumerate((0.10, 0.10, 0.50)):
        focus = {k: p for k, p in group.items() if j != 2 or k >= 76}
        a, b = (errors(focus, m, j) for m in ("control", arm))
        d = delta(a, b)
        changes.append(d)
        print("main", j, len(a), median(a.values()), median(b.values()), d, "hold", d > limit)
        for model, data in (("control", a), (arm, b)):
            ranked = sorted(data, key=data.get)
            print("median keys", model, ranked[(len(data) - 1) // 2 : len(data) // 2 + 1])
        if arm not in ("control", "shift"):
            for count in (1, 2):
                print("omit", count, *omit_ranges(a, b, limit, count))
    return changes


def timing(group):
    for key, (lo, hi) in sorted(group.items()):
        for r in (lo, hi):
            for m in ("real", *ARMS):
                fixed = (r[m]["start"] - r["t"]) * 1000
                crossing = r[m]["own"]
                if min(fixed, crossing) < -20:
                    print("pre-MIDI", key, r["dyn"], m, fixed, crossing)
    for m in ("curve", "joint"):
        for j in (1, 4):
            a, b = (errors(group, model, j) for model in ("control", m))
            print("key66", m, j, b[66] - a[66])
        high = {k: p for k, p in group.items() if k >= 76}
        a, b = (errors(high, model, 2) for model in ("control", m))
        early = [k for k, (lo, _) in high.items() if lo["real"]["start"] + 0.020 < lo["t"]]
        print("high attack", m, {k: b[k] - a[k] for k in sorted(high)}, delta(a, b, (84, 93)),
              "omit pre-MIDI", sorted(early), delta(a, b, early))


def factorial(group):
    for j in (0, 1, 2):
        signed, absolute = [], []
        for pair in group.values():
            s, e, c, x = [span(pair, m, j) - span(pair, "real", j) for m in ARMS[1:]]
            signed.append(x - c - e + s)
            absolute.append(abs(x) - abs(c) - abs(e) + abs(s))
        print("interaction", j, median(signed), median(absolute),
              "absolute of signed", median(map(abs, signed)), sum(abs(d) > 0.10 for d in signed))


def diagnose(group, arm, label):
    print(label, arm, len(group))
    worse = []
    for j in range(5):
        a, b = (errors(group, m, j) for m in ("control", arm))
        diff = {k: b[k] - a[k] for k in group}
        worse.append({k for k in diff if diff[k] > 0})
        print(j, "delta/paired/better/worse/worst", round(delta(a, b), 6), round(median(diff.values()), 6),
              sum(x < 0 for x in diff.values()), len(worse[j]), max((round(x, 6), k) for k, x in diff.items()))
    print("either/both/any3/all3", len(worse[0] | worse[1]), len(worse[0] & worse[1]),
          len(set.union(*worse[:3])), sorted(set.intersection(*worse[:3])))
    shift = {k: lo[arm]["own"] - lo["control"]["own"] for k, (lo, _) in group.items()}
    print("12% change ms", median(shift.values()), max((abs(v), k) for k, v in shift.items()))


def main():
    index = read()
    print("v>=32", sum(r["v"] >= 32 for r in index.values()))
    holds = {m: False for m in ARMS}
    gains = {m: False for m in ARMS}
    for source, low, high in (("b1", 12, 111), ("maps", "P", "F")):
        rows = [r for r in index.values() if r["set"] == source]
        group = pairs(index, source, low, high)
        if source == "maps":
            timing(group)
        print(source, sorted((k, lo["v"], hi["v"], lo.get("ped")) for k, (lo, hi) in group.items()))
        factorial(group)
        for arm in ARMS:
            changed = Counter(r["v"] for r in rows if r[arm]["hash"] != r["control"]["hash"])
            peak = max(r[arm]["peak"] for r in rows)
            print(source, arm, "peak", peak, "hold", peak >= 0.999, "changed", sorted(changed.items()))
            body, bright, attack = primary(group, arm)
            holds[arm] |= peak >= 0.999 or max(body, bright) > 0.10 or attack > 0.50
            gains[arm] |= min(body, bright) < -0.50
            if arm in ("control", "shift"):
                continue
            for label, (a, b) in BANDS.items():
                diagnose({k: p for k, p in group.items() if a <= k <= b}, arm, label)
            if source == "maps":
                for pedal in (0, 1):
                    diagnose({k: p for k, p in group.items() if p[0]["ped"] == pedal}, arm, f"ped{pedal}")
                for a, b in ((1, 12), (13, 31), (32, 127)):
                    diagnose({k: p for k, p in group.items() if a <= p[0]["v"] <= b}, arm, f"P{a}-{b}")
            else:
                for v in range(12, 111, 11):
                    diagnose(pairs(index, source, v, v + 11), arm, f"{v+11}-{v}")
    for arm in ARMS:
        print("acoustic-only", arm, "hold", holds[arm], "gain", gains[arm])


if __name__ == "__main__":
    main()
