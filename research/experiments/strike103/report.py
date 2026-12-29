"""R103. Check coupled.cpp against R98, then report the predeclared contrasts."""
import argparse
from itertools import product
from math import isclose
from pathlib import Path
import sys

import numpy as np

if not __package__:  # Also support running this file directly as in R98.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.experiments.closure98.report import read as read98
from research.experiments.strike103.felt import goal, shape


RATES = (48000, 96000)
LAWS = "JKPL"
KEYS = range(81, 109)
FIELDS = ("midi law short rate command launch power K point peak first last bursts "
          "remaining rebound impulse F1 phi at_release at_12ms").split()
MID = slice(19, 80)  # inclusive commands 20..80, after removing the C7 probe


def check(ok, label):
    if not np.all(ok):
        raise ValueError(label)


def read(path):
    a = np.genfromtxt(path, names=True, delimiter=",", dtype=None, encoding="utf-8-sig",
                      loose=False)
    check(a.dtype.names == tuple(FIELDS), "unexpected header")
    check(a.shape == (len(LAWS)*2*len(RATES)*(len(KEYS)*127+1),), "wrong row count")
    for name in FIELDS:
        if name != "law":
            check(np.isfinite(a[name]), f"nonfinite {name}")
    for name in "midi short rate command first last bursts remaining".split():
        check(a[name].dtype.kind == "i", f"expected integer {name}")
    for name in "launch power K point peak bursts rebound impulse F1 phi at_release at_12ms".split():
        check(a[name] > 0, f"nonpositive {name}")
    check(a["peak"] < 950, "force cap")
    check((a["rebound"] < a["launch"]) & (a["remaining"] == 0), "rebound/contact")
    check((a["first"] >= 0) & (a["last"] <= .012*a["rate"])
          & (a["last"] - a["first"] >= 2*a["bursts"] - 1), "contact window")
    check(a["F1"] <= a["impulse"], "impossible force spectrum")

    rows, probes = {}, {}
    for tag in product(RATES, LAWS, (0, 1)):
        rate, law, short = tag
        r = a[(a["rate"] == rate) & (a["law"] == law) & (a["short"] == short)]
        c = r[r["command"] == 0]
        check(len(c) == 1 and c[0]["midi"] == 96 and abs(c[0]["launch"]-2.5) <= 1e-5,
              f"C7 probe {tag}")
        probes[tag] = c[0]
        x = np.sort(r[r["command"] != 0], order=["midi", "command"]).reshape(len(KEYS), 127)
        check(x["midi"] == np.arange(81, 109)[:, None], f"key grid {tag}")
        check(x["command"] == np.arange(1, 128), f"command grid {tag}")
        check(np.diff(x["launch"]) > 0, f"launch order {tag}")
        rows[tag] = x

    for tag, x in rows.items():
        rate, law, short = tag
        for g in (rows, probes):
            r, base = g[tag], g[48000, "J", 0]
            same, felt = g[48000, "J", short], g[48000, law, 0]
            check(r["launch"] == base["launch"], f"launch mismatch {tag}")
            for name in ("point", "phi"):
                check(r[name] == same[name], f"{name} mismatch {tag}")
            for name in ("power", "K"):
                check(r[name] == felt[name], f"{name} mismatch {tag}")
            mass = r["impulse"] / (r["launch"] + r["rebound"])
            ref = base["impulse"] / (base["launch"] + base["rebound"])
            check(np.isclose(mass, ref, rtol=.001, atol=0), f"mass mismatch {tag}")
        b = np.array([goal(k)[1] for k in KEYS])[:, None]
        expected = 1.24 if law in "JK" else (1+b)/(1-b)
        check(np.isclose(x["power"], expected, rtol=1e-6), f"power {tag}")
        for name in ("point", "phi", "power"):
            check(np.ptp(x[name], axis=1) == 0, f"variable {name} {tag}")
            check(probes[tag][name] == x[name][96-81, 0], f"C7 {name} {tag}")
        if law in "PL":
            check(np.ptp(x["K"], axis=1) == 0, f"variable stiffness {tag}")
        if short:
            normal = rows[rate, law, 0]
            for name in FIELDS:
                if name != "short":
                    check(x[name][0] == normal[name][0], f"A5 symmetry {tag} {name}")
            check(x["point"][1:] < normal["point"][1:], f"strike direction {tag}")
            check(x["point"][x["midi"] >= 96] == 1/16, f"short strike {tag}")
    print(f"validated {len(a)} rows, maximum force {max(a['peak']):.6f} N")
    return rows, probes


def control(rows, path):
    errors = []
    for (k, v, rate, cap), ref in read98(path).items():
        if rate not in RATES or cap != 16000:
            continue
        r = rows[rate, "J", 0][k-81, v-1]
        delta = []
        for field, prior in (("F1", "f1_abs_ns"), ("peak", "peak_n"), ("rebound", "rebound_m_s")):
            check(isclose(r[field], ref[prior], rel_tol=1e-8), f"R98 {field} {k} {v} {rate}")
            delta.append(abs(r[field]/ref[prior]-1))
        errors.append(delta)
    check(len(errors) == 168, "incomplete R98 overlap")
    print("R98 168 maximum relative errors F1 peak rebound", *np.max(errors, axis=0))


def wall():
    # J uses rounded continuous peaks from R101. The others target its regression by design.
    a, b = goal(101)
    for law in LAWS:
        low, high = (2917, 3531) if law == "J" else (a, a*4**b)
        p = 1.24 if law in "JK" else (1+b)/(1-b)
        loss = .9 if law == "L" else .03
        f = [2794, 4000, 5000]
        if law == "K":
            f.extend(range(2500, 3201, 5))
        _, e, levels = shape(p, loss, np.array(f)/low)
        if law == "K":
            i = 3 + np.argmin(levels[3:])
            print("K local minimum (5 Hz grid)", f[i], round(levels[i], 5))
        _, _, loud = shape(p, 4*loss if law == "J" else loss, [2794/high])
        y = np.array(levels[:3] + loud)
        err = max(abs(y - [.52, .25, .11, .99]))
        print(f"F7 {law} peaks Hz {low:.2f} {high:.2f} e(1) {e:.4f} shape", *y.round(4),
              f"max {err:.4f} pass={err <= .15}")


def db(x):
    return 20*np.log10(x)


def report(rows, probes):
    primary = {}
    for tag, x in rows.items():
        rate, law, short = tag
        j = rows[rate, "J", 0]
        same = rows[rate, "J", short]
        mid = x[:, MID]
        change = np.diff(db(x["at_12ms"]))
        drop = change < -.5
        m = db(mid["at_12ms"]/j["at_12ms"][:, MID])
        matched = db(mid["at_12ms"]/same["at_12ms"][:, MID])
        f = db(mid["F1"]/j["F1"][:, MID])
        excitation = f + db(mid["phi"]/j["phi"][:, MID])
        release = db(mid["at_release"]/j["at_release"][:, MID])
        k, v = np.unravel_index(m.argmin(), m.shape)
        print(f"{rate} {law}{short} reversals={drop.sum()} worst={change.min():.3f} dB",
              f"deficits={(m < -12).sum()} matched={(matched < -12).sum()}",
              f"worst={m.min():.3f} dB at {81+k}/{20+v}")
        if rate == 48000:
            primary[law, short] = drop, m < -12
        else:
            d48, m48 = primary[law, short]
            print("  same cases at both rates", (drop & d48).sum(), (m48 & (m < -12)).sum())
        print("  median dB F1 phi*F1 release 12ms |12ms-excitation|",
              *(round(np.median(z), 4) for z in (f, excitation, release, m, abs(m-excitation))),
              "deficit disagreements", np.count_nonzero((excitation < -12) != (m < -12)))
        # Exploratory check restricted to speeds between the two F7 observations.
        inside = (mid["launch"] >= 1) & (mid["launch"] <= 4)
        pairs = (x["launch"][:, :-1] >= 1) & (x["launch"][:, 1:] <= 4)
        print(f"  1-4 m/s reversals={drop[pairs].sum()}/{pairs.sum()}",
              f"deficits={(m[inside] < -12).sum()}/{inside.sum()}")
        span = (x["last"] - x["first"])*1000/rate
        c = probes[tag]
        print(f"  peak={x['peak'].max():.3f} N max span={span.max():.4f} ms",
              f"delay={(x['first'] > 0).sum()} max={x['first'].max()} samples",
              f"multiple={(x['bursts'] > 1).sum()} min rebound={x['rebound'].min():.5f} m/s")
        print(f"  C7 span={(c['last']-c['first'])*1000/rate:.5f} ms bursts={c['bursts']}",
              f"F1={1e3*c['F1']:.5f} mNs phi={c['phi']:.5f} 12ms={c['at_12ms']:.5f}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forces")
    parser.add_argument("closure98")
    args = parser.parse_args()
    rows, probes = read(args.forces)
    control(rows, args.closure98)
    wall()
    report(rows, probes)
