"""R99. Validate the R98 and R99 force grids and compare matched strikes."""
import argparse
import csv
from itertools import product
from math import dist, hypot, isclose, isfinite, log10
from statistics import median

STRIKES = list(product(range(88, 109), (34, 78, 100, 111)))
RATES = (44100, 48000, 96000)
MODELS = "JABCD"
INDEX = ("midi", "velocity", "rate_hz", "cutoff_hz")
FIELDS = (*INDEX, "n16", "n", "transfer_upper", "tail_static_m_per_n", "launch_m_s",
          "mass_kg", "stiffness_n", "peak_n", "impulse_ns", "positive_s", "span_s",
          "bursts", "rebound_m_s", *(f"f{i}_{x}" for i in range(1, 4)
                                    for x in ("hz", "re_ns", "im_ns", "abs_ns")))
FIXED = ("n16", "transfer_upper", "launch_m_s", "mass_kg", "stiffness_n", "f1_hz", "f2_hz", "f3_hz")


def read(path, grid, fixed, variants=False):
    rows = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != (["variant"] if variants else []) + list(FIELDS):
            raise ValueError(f"{path}: unexpected header")
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path}:{reader.line_num}: wrong column count")
            key = (*(int(row[x]) for x in INDEX), row.pop("variant", "J"))
            r = {name: float(value) for name, value in row.items()}
            if key not in grid or not all(map(isfinite, r.values())):
                raise ValueError(f"unexpected, duplicate or nonfinite row {key}")
            grid.remove(key)
            params = tuple(r[x] for x in FIXED)
            if fixed.setdefault(key[:2], params) != params:
                raise ValueError(f"inconsistent strike {key}")
            impulse = r["impulse_ns"]
            momentum = r["mass_kg"] * (r["launch_m_s"] + r["rebound_m_s"])
            if not (0 < r["peak_n"] < 950 and r["bursts"] == 1 and r["rebound_m_s"] > 0
                    and 0 < r["positive_s"] <= r["span_s"] < .025 and impulse > 0
                    and abs(impulse - momentum) <= .001 * impulse and r["f1_abs_ns"] > 0):
                raise ValueError(f"contact check {key}")
            for i in range(1, 4):
                mag = hypot(r[f"f{i}_re_ns"], r[f"f{i}_im_ns"])
                if not isclose(mag, r[f"f{i}_abs_ns"], rel_tol=1e-12) or mag > impulse:
                    raise ValueError(f"spectrum check {key}, n={i}")
            rows[key] = r
    if grid:
        raise ValueError(f"{path}: missing {len(grid)} rows")
    return rows


def load(closure, residual):
    fixed = {}
    old = read(closure, {(k, v, rate, cap, "J") for k, v in STRIKES
                         for rate in (48000, 96000, 384000, 768000, 1536000)
                         for cap in (16000, 64000, 96000) if rate >= 384000 or cap == 16000}, fixed)
    new = read(residual, {(k, v, rate, 16000, model) for k, v in STRIKES
                          for rate in RATES for model in MODELS}, fixed, variants=True)
    overlap = old.keys() & new.keys()
    for key in overlap:
        if old[key] != new[key]:
            raise ValueError(f"J differs from R98 at {key}")
    print(f"R98={len(old)} R99={len(new)} identical_J={len(overlap)}")
    return {(k, v): old[k, v, 1536000, 96000, "J"] for k, v in STRIKES}, new


def metrics(row, ref):
    def db(field):
        return abs(20 * log10(row[field] / ref[field]))

    a, b = [tuple(r[f"f{i}_abs_ns"] for i in range(1, 4)) for r in (row, ref)]
    return (db("f1_abs_ns"), 100 * dist(a, b) / hypot(*b), db("peak_n"),
            1000 * row["impulse_ns"], 100 * abs(row["impulse_ns"] / ref["impulse_ns"] - 1))


def report(refs, rows):
    primary = [(k, v) for k, v in STRIKES if k >= 97 and v >= 100]
    secondary = [kv for kv in STRIKES if kv not in primary]
    passed = []
    for label, strikes in [("primary", primary), ("secondary", secondary)]:
        print(f"\n{label} n={len(strikes)} per model and rate, absolute errors except impulse")
        print("Hz M H1_dB_med H1_dB_max worst_key/vel E123_%_med peak_dB_med impulse_mNs_med impulse_%_med H1_worse_than_J")
        for rate in RATES:
            for model in MODELS:
                values = [metrics(rows[k, v, rate, 16000, model], refs[k, v]) for k, v in strikes]
                h1, e123, peak, impulse, delta = map(median, zip(*values))
                worst, (k, v) = max((x[0], kv) for x, kv in zip(values, strikes))
                if model == "J":
                    baseline = values
                    base = h1, worst, e123
                elif label == "primary" and h1 <= base[0] / 2 and worst <= base[1] and e123 < base[2]:
                    passed.append(model)
                worse = sum(x[0] > y[0] for x, y in zip(values, baseline))
                print(f"{rate} {model} {h1:.5f} {worst:.5f} {k}/{v} {e123:.5f} "
                      f"{peak:.5f} {impulse:.5f} {delta:.5f} {worse}")
    print("primary pass at all rates:", [m for m in MODELS[1:] if passed.count(m) == len(RATES)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("closure98_csv")
    parser.add_argument("residual99_csv")
    args = parser.parse_args()
    report(*load(args.closure98_csv, args.residual99_csv))
