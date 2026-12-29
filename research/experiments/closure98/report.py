"""R98. Check and summarize one complete closure.cpp CSV."""
import argparse
import csv
from math import atan2, degrees, hypot, isclose, isfinite, log10
from statistics import median


def read(path):
    grid = {(k, v, s, c) for k in range(88, 109) for v in (34, 78, 100, 111)
            for s in (48000, 96000, 384000, 768000, 1536000)
            for c in (16000, 64000, 96000) if s >= 384000 or c == 16000}
    rows, fixed = {}, {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = tuple(int(row[x]) for x in ("midi", "velocity", "rate_hz", "cutoff_hz"))
            r = {name: float(x) for name, x in row.items()}
            if key not in grid or not all(map(isfinite, r.values())):
                raise ValueError(f"unexpected, duplicate or nonfinite row {key}")
            grid.remove(key)
            params = tuple(r[x] for x in ("n16", "transfer_upper", "launch_m_s", "mass_kg",
                                          "stiffness_n", "f1_hz", "f2_hz", "f3_hz"))
            if fixed.setdefault(key[:2], params) != params:
                raise ValueError(f"inconsistent baseline {key}")
            momentum = r["mass_kg"] * (r["launch_m_s"] + r["rebound_m_s"])
            if not (0 < r["peak_n"] < 950 and 0 < r["positive_s"] <= r["span_s"] < .025
                    and r["impulse_ns"] > 0 and r["f1_abs_ns"] > 0
                    and abs(r["impulse_ns"] - momentum) <= .001 * r["impulse_ns"]):
                raise ValueError(f"contact check {key}")
            for n in (1, 2, 3):
                mag = hypot(r[f"f{n}_re_ns"], r[f"f{n}_im_ns"])
                if not isclose(mag, r[f"f{n}_abs_ns"], rel_tol=1e-12) or mag > r["impulse_ns"]:
                    raise ValueError(f"spectrum check {key}, n={n}")
            rows[key] = r
    if grid:
        raise ValueError(f"missing {len(grid)} rows")
    return rows


def report(rows):
    print(f"rows={len(rows)}")
    strong = [(k, v) for k in range(97, 109) for v in (100, 111)]

    def f1(k, v, rate, cap):
        return rows[k, v, rate * 1000, cap * 1000]["f1_abs_ns"]

    def d(k, v, rate=1536, cap=96):
        return 20 * log10(f1(k, v, rate, cap) / f1(k, v, rate, 16))

    def summary(label, values):
        peak, key = max((abs(x), kv) for kv, x in zip(strong, values, strict=True))
        print(f"{label} |dB| median={median(map(abs, values)):.6f} max={peak:.6f} at {key}")
        return peak

    converged = True
    for s, c in [(768, 96), (1536, 64), (384, 96)]:
        error = summary(f"D({s},{c}) - D(1536,96)", [d(k, v, s, c) - d(k, v) for k, v in strong])
        if s != 384 and error > .05:
            converged = False
    for rate in (48, 96):
        summary(f"16 kHz, rate {rate}/1536", [20 * log10(f1(k, v, rate, 16) / f1(k, v, 1536, 16))
                                             for k, v in strong])

    for velocities in [(100, 111), (34, 78)]:
        target, other = [], []
        for k in range(98, 109):
            for v in velocities:
                jump = d(k, v) - d(k - 1, v)
                if k in (98, 102, 106):
                    target.append(abs(jump))
                    print(f"k={k} v={v} D_prev={d(k-1,v):+.6f} D={d(k,v):+.6f} jump={jump:+.6f} dB")
                else:
                    other.append(abs(jump))
        a, b = median(target), median(other)
        ratio = f"{a/b:.3f}" if b else "undefined"
        print(f"v={velocities} medians (dB) target={a:.6f} other={b:.6f} ratio={ratio}")
        if velocities == (100, 111):
            passed = a >= .25 and a >= 2 * b
            print("primary:", "unresolved" if not converged else "supported" if passed else "rejected")

    print("v=111, rate 1536 kHz: key cap_kHz peak_N impulse_mNs positive_us f1_mNs f2_mNs f3_mNs f1_deg")
    for k in (98, 102, 106):
        for c in (16, 96):
            r = rows[k, 111, 1536000, c * 1000]
            print(k, c, f"{r['peak_n']:.3f} {1000*r['impulse_ns']:.5f} {1e6*r['positive_s']:.3f}",
                  *(f"{1000*r[f'f{n}_abs_ns']:.5f}" for n in (1, 2, 3)),
                  f"{degrees(atan2(r['f1_im_ns'], r['f1_re_ns'])):.2f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    report(read(parser.parse_args().csv))
