"""R105. Validate surface.cpp and separate solver, branch and sampling effects."""
import argparse
from itertools import product
from pathlib import Path
import sys

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from research.experiments.strike103.report import FIELDS, MID, RATES, check, db, read as read103


FRACTIONS = (0., .15, .30)
CONDITIONS = tuple(product("PL", (0, 1), FRACTIONS))


def read(surface, baseline):
    rows, probes = read103(baseline)
    a = np.genfromtxt(surface, names=True, delimiter=",", dtype=None, encoding="utf-8-sig",
                      loose=False)
    check(a.dtype.names == ("fraction", *FIELDS), "unexpected surface header")
    check(a.shape == (len(CONDITIONS)*len(RATES)*(28*127+1),), "wrong row count")
    for name in a.dtype.names:
        if name != "law":
            check(np.isfinite(a[name]), f"nonfinite {name}")
    for name in "midi short rate command first last bursts remaining".split():
        check(a[name].dtype.kind == "i", f"expected integer {name}")
    for name in "launch power K point peak bursts rebound impulse F1 phi at_release at_12ms".split():
        check(a[name] > 0, f"nonpositive {name}")
    check(a["peak"] < 950, "force cap")
    check(a["rebound"] < a["launch"], "rebound speed")
    check(a["F1"] <= a["impulse"], "force spectrum")
    end = a["rate"]*12//1000
    check((a["first"] >= 0) & (a["last"] <= end)
          & (a["last"] - a["first"] >= 2*a["bursts"] - 1), "contact window")
    # Contact may outlast this window. A retreating hammer need not be detached.
    active = a["remaining"] != 0
    check(a["remaining"][active] == a["rate"][active]*13//1000, "contact countdown")
    check(a["last"][~active] < end[~active], "premature retirement")
    print(f"R105 rows={len(a)} max_N={a['peak'].max():.8f} min_retreat_m_s={a['rebound'].min():.9f}",
          f"active={active.sum()} last_sample_positive={(a['last']==end).sum()}")
    if active.any():
        commands = a["command"][active]
        print(f"active commands={commands.min()}..{commands.max()}",
              f"in_20..80={((commands>=20) & (commands<=80)).sum()}")

    tests, references = {}, {}
    for rate, law, short in product(RATES, "PL", (0, 1)):
        ref = np.append(probes[rate, law, short], rows[rate, law, short])
        references[rate, law, short] = ref
        for fraction in FRACTIONS:
            tag = rate, law, short, fraction
            g = a[(a["rate"] == rate) & (a["law"] == law) & (a["short"] == short)
                  & (a["fraction"] == fraction)]
            check(len(g) == len(ref), f"missing or extra rows {tag}")
            g = np.sort(g, order=["midi", "command"])
            probe = g["command"] == 0
            g = np.concatenate((g[probe], g[~probe]))
            for name in "midi command launch power K point phi".split():
                check(g[name] == ref[name], f"{tag} inconsistent {name}")
            mass = g["impulse"]/(g["launch"]+g["rebound"])
            m0 = ref["impulse"]/(ref["launch"]+ref["rebound"])
            check(np.isclose(mass, m0, rtol=.001, atol=0), f"{tag} impulse mismatch")
            if short:
                for name in FIELDS:
                    if name != "short":
                        check(g[name][1:128] == tests[rate, law, 0, fraction][name][1:128],
                              f"{tag} A5 mismatch {name}")
            tests[tag] = g
    return rows, references, tests


def grid(records):
    # C7 at 2.5 m/s enters physical checks only. Never pair it with command 1.
    return records[1:].reshape(28, 127)


def measures(x, j):
    v = x["at_12ms"]
    step = np.diff(db(v))
    mid = db(v[:, MID]/j["at_12ms"][:, MID])
    return step, mid


def summarize(tag, records, j, zero):
    x = grid(records)
    step, mid = measures(x, j)
    rev, lost = step < -.5, mid < -12
    active = x["remaining"] != 0
    complete = ~(active[:, :-1] | active[:, 1:])
    ratio = records["rebound"]/records["launch"]
    gain = db(x["at_12ms"][:, MID]/zero["at_12ms"][:, MID])
    within = (x["launch"][:, :-1] >= 1) & (x["launch"][:, 1:] <= 4)
    force_drop = np.diff(db(x["F1"])) < -.5
    k, v = np.unravel_index(step.argmin(), step.shape)
    print(tag, f"reversals={rev.sum()} deficits={lost.sum()}",
          f"median_J_dB={np.median(mid):+.4f} worst_J_dB={mid.min():+.4f}",
          f"median_gain_vs_zero_dB={np.median(gain):+.4f}")
    print(f"  peak_N={records['peak'].max():.6f} min_retreat_m_s={records['rebound'].min():.8f}",
          f"retreat/launch={ratio.min():.5f}..{ratio.max():.5f}",
          f"active={(records['remaining']!=0).sum()} bursts>1={(records['bursts']>1).sum()}")
    print(f"  complete_only reversals={(rev & complete).sum()}/{complete.sum()}",
          f"deficits={(lost & ~active[:, MID]).sum()}/{(~active[:, MID]).sum()}")
    print(f"  min_step_dB={step.min():+.5f} at MIDI={81+k} command={v+1}->{v+2}",
          f"also_F1_drop={(rev & force_drop).sum()} in_20..80={rev[:,19:79].sum()}",
          f"in_1..4_m_s={rev[within].sum()}/{within.sum()}")
    return rev, lost


def solver_effect(ref, zero, j):
    before, after = grid(ref), grid(zero)
    a, b = measures(before, j)
    c, d = measures(after, j)
    delta = abs(db(after["at_12ms"]/before["at_12ms"]))
    print("  zero vs R103 max abs differences",
          *(f"{name}={abs(zero[name]-ref[name]).max():.8g}" for name in ("peak", "rebound", "F1")),
          f"motion_dB_median={np.median(delta):.6g} max={delta.max():.5f}",
          f"reversal_flips={np.count_nonzero((a < -.5) != (c < -.5))}",
          f"deficit_flips={np.count_nonzero((b < -12) != (d < -12))}")


def report(rows, references, tests):
    for rate in RATES:
        j = rows[rate, "J", 0]
        print(rate, "J normal R103 reversals", (np.diff(db(j["at_12ms"])) < -.5).sum())
    for law, short in product("PL", (0, 1)):
        for f in (None, *FRACTIONS):
            cases = []
            steps = []
            label = "R103" if f is None else f"{f:.2f}"
            for rate in RATES:
                j = rows[rate, "J", 0]
                ref = references[rate, law, short]
                zero = tests[rate, law, short, 0.]
                g = ref if f is None else tests[rate, law, short, f]
                cases.append(summarize(f"{law}{short} {label} {rate}", g, j, grid(zero)))
                steps.append(np.diff(db(grid(g)["at_12ms"])))
                if f == 0:
                    solver_effect(ref, zero, j)
            for name, (a, b) in zip(("reversals", "deficits"), zip(*cases), strict=True):
                print(f"  {name} both={(a & b).sum()} only48={(a & ~b).sum()} only96={(b & ~a).sum()}")
            # Largest drop seen even on the less adverse of the two grids.
            paired = np.maximum(*steps)
            if paired.min() < -.5:
                k, v = np.unravel_index(paired.argmin(), paired.shape)
                print(f"  common drop MIDI={81+k} command={v+1}->{v+2} dB",
                      *(f"{s[k,v]:+.5f}" for s in steps))
            if f is not None:
                fail = any(mask.any() for pair in cases for mask in pair)
                print("  coupled motion", "reject" if fail else "within thresholds")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("surface")
    parser.add_argument("forces103")
    args = parser.parse_args()
    report(*read(args.surface, args.forces103))
