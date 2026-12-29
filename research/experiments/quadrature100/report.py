"""Check R98, R99 and R100 CSVs and report the paired R100 comparisons."""
import argparse
import csv
from itertools import product
from math import hypot, isclose, isfinite, log10, pi, sin
from statistics import median


RATES = (44100, 48000, 96000)
BLOWS = tuple(product(range(88, 109), (34, 78, 100, 111)))
CASES = "JTHSZN"
FIXED = "n16 transfer_upper launch_m_s mass_kg stiffness_n f1_hz f2_hz f3_hz".split()
FIELDS = ("midi velocity rate_hz cutoff_hz n16 n transfer_upper tail_static_m_per_n "
          "launch_m_s mass_kg stiffness_n peak_n impulse_ns positive_s span_s bursts rebound_m_s").split()
FIELDS += [f"f{n}_{s}" for n in (1, 2, 3) for s in ("hz", "re_ns", "im_ns", "abs_ns")]


def read(path, variants, fixed):
    grid = [(s, 16000) for s in RATES] if variants else [
        (s, c) for s in (48000, 96000, 384000, 768000, 1536000)
        for c in (16000, 64000, 96000) if s >= 384000 or c == 16000]
    pending = {(k, v, s, c, m) for k, v in BLOWS for s, c in grid for m in variants or ("",)}
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != (["variant"] if variants else []) + FIELDS:
            raise ValueError(f"{path} unexpected header")
        for row in reader:
            key = (*[int(row[x]) for x in FIELDS[:4]], row.pop("variant", ""))
            if key not in pending or None in row or None in row.values():
                raise ValueError(f"{path} unexpected, duplicate or malformed row {key}")
            pending.remove(key)
            r = {name: float(x) for name, x in row.items()}
            params = tuple(r[x] for x in FIXED)
            if not all(map(isfinite, r.values())) or fixed.setdefault(key[:2], params) != params:
                raise ValueError(f"{path} nonfinite or inconsistent baseline {key}")
            if key[3] == 16000 and (r["n16"] != r["n"] or r["tail_static_m_per_n"] != 0):
                raise ValueError(f"{path} unexpected explicit modes {key}")
            p = r["mass_kg"] * (r["launch_m_s"] + r["rebound_m_s"])
            if not (0 < r["peak_n"] < 950 and 0 < r["positive_s"] <= r["span_s"] < .025
                    and r["rebound_m_s"] > 0 and r["bursts"].is_integer() and r["bursts"] >= 1
                    and r["impulse_ns"] > 0 and abs(p - r["impulse_ns"]) <= .001 * r["impulse_ns"]):
                raise ValueError(f"{path} contact check {key}")
            for n in (1, 2, 3):
                mag = hypot(r[f"f{n}_re_ns"], r[f"f{n}_im_ns"])
                if not (0 < mag <= r["impulse_ns"] and isclose(mag, r[f"f{n}_abs_ns"], rel_tol=1e-12)):
                    raise ValueError(f"{path} spectrum check {key} n={n}")
            rows[key] = r
    if pending:
        raise ValueError(f"{path} missing {len(pending)} rows")
    return rows


def controls(base, old, current):
    for k, v in BLOWS:
        for s in RATES:
            key = k, v, s, 16000
            for case, ref, label in (("J", old, "J"), ("T", old, "B"), ("J", base, "")):
                if ref is base and s == 44100:
                    continue
                a, b = current[key + (case,)], ref[key + (label,)]
                if a != b:
                    names = [field for field in FIELDS if a[field] != b[field]]
                    raise ValueError(f"control mismatch {case} vs {label or 'R98'} {key} {names}")
    print(f"validated R98={len(base)} R99={len(old)} R100={len(current)}")
    print("exact numeric controls J=R99.J 252, T=R99.B 252, J=R98 168")


def errors(a, ref):
    r = [ref[f"f{n}_abs_ns"] for n in (1, 2, 3)]
    d = [a[f"f{n}_abs_ns"] - r[n-1] for n in (1, 2, 3)]
    scale = hypot(*r)

    def db(field):
        return abs(20 * log10(a[field] / ref[field]))

    return dict(E23=100 * hypot(*d[1:]) / scale, E123=100 * hypot(*d) / scale,
                F1_dB=db("f1_abs_ns"), peak_dB=db("peak_n"),
                impulse_pct=100 * abs(a["impulse_ns"] / ref["impulse_ns"] - 1),
                positive_us=1e6 * abs(a["positive_s"] - ref["positive_s"]),
                span_us=1e6 * abs(a["span_s"] - ref["span_s"]),
                rebound_m_s=abs(a["rebound_m_s"] - ref["rebound_m_s"]),
                bursts=abs(a["bursts"] - ref["bursts"]))


def summarize(base, current, blows, rate):
    scores = {m: {b: errors(current[b + (rate, 16000, m)], base[b + (1536000, 96000, "")])
                  for b in blows} for m in CASES}
    fields = scores["J"][blows[0]].keys()
    print(f"rate={rate} n={len(blows)} median absolute errors, E23/E123 in percent")
    print("case", *fields, "burst_changes")
    for m, series in scores.items():
        print(m, *(f"{median(row[f] for row in series.values()):.6f}" for f in fields),
              sum(row["bursts"] != 0 for row in series.values()))

    def diff(pair, b, field):
        return scores[pair[0]][b][field] - scores[pair[1]][b][field]

    print("paired E23 percentage points, negative improves")
    print("pair median negative positive max at(midi,velocity)")
    passed = True
    for pair in ("ST", "ZH", "HT", "ZS", "ZT", "TJ", "ZN", "interaction"):
        deltas = {b: diff(pair, b, "E23") if pair != "interaction" else
                  diff("ZH", b, "E23") - diff("ST", b, "E23") for b in blows}
        values = deltas.values()
        mid = median(values)
        print(pair, f"{mid:+.6f}", sum(x < 0 for x in values), sum(x > 0 for x in values),
              f"{max(values):+.6f}", max(deltas, key=deltas.get))
        if pair in ("ST", "ZH"):
            passed &= mid < 0
    for pair in ("ST", "ZH", "ZT"):
        for field in ("E123", "F1_dB", "peak_dB"):
            deltas = {b: diff(pair, b, field) for b in blows}
            print("max delta", pair, field, f"{max(deltas.values()):+.6f}", max(deltas, key=deltas.get),
                  "worse", sum(x > 0 for x in deltas.values()))
    return passed


def held_check(base, current):
    """Post-hoc sensitivity to the rectangular forcing, not part of the decision rule."""
    for rate in RATES:
        scores = []
        for key, velocity in BLOWS:
            ref = base[key, velocity, 1536000, 96000, ""]
            trial = current[key, velocity, rate, 16000, "Z"].copy()
            for i in (1, 2, 3):
                u = pi * trial[f"f{i}_hz"] / rate
                trial[f"f{i}_abs_ns"] *= sin(u) / u
            z = errors(trial, ref)
            t = errors(current[key, velocity, rate, 16000, "T"], ref)
            scores.append((key >= 97 and velocity >= 100, z, t))
        print("held Z", rate, "primary E123/F1_dB",
              *(round(median(z[f] for main, z, _ in scores if main), 6)
                for f in ("E123", "F1_dB")),
              "E123 better than T", sum(z["E123"] < t["E123"] for _, z, t in scores),
              "of", len(scores))


def report(r98, r99, r100):
    fixed = {}
    base = read(r98, "", fixed)
    old = read(r99, "JABCD", fixed)
    current = read(r100, CASES, fixed)
    controls(base, old, current)
    print("R100 bursts", sorted({row["bursts"] for row in current.values()}))
    supported = True
    for lo, hi in ((97, 108), (88, 96)):
        for velocities in ((100, 111), (34, 78)):
            primary = lo == 97 and velocities == (100, 111)
            blows = list(product(range(lo, hi + 1), velocities))
            print(f"\n{'primary' if primary else 'secondary'} midi={lo}-{hi} velocity={velocities}")
            for rate in RATES:
                passed = summarize(base, current, blows, rate)
                if primary:
                    supported &= passed
    print("primary", "supported" if supported else "not supported")
    held_check(base, current)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("r98", "r99", "r100"):
        parser.add_argument(arg)
    report(**vars(parser.parse_args()))
