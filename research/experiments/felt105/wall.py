"""R105. Continuous rigid contact, without the string solver or sample grid."""
import argparse
from math import pi
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

from research.experiments.shock101.measure import REGRESSION, OBSERVED, frequency
from research.experiments.strike103.felt import goal


def wall(midi, launch, p, loss, factor, fraction):
    # mm, ms, m/s. The hammer mass cancels. Use the product's stretched F1.
    cents = np.interp(midi, [81, 93, 105], [3., 10., 26.])
    w = 2*pi*.440*2**((midi-69 + cents/100)/12)

    def acceleration(x, v, y):
        core = .001 * factor * np.maximum(x, 0)**p * np.clip(1 + (loss/launch)*v, .18, 1.9)
        return core + fraction*w*w*np.maximum(x-y, 0)

    def contact(_, state):
        x, v, y = state
        return v, -acceleration(x, v, y), w*(max(x, 0)-y)

    def leave(_, state):
        return state[0]

    leave.direction = -1
    leave.terminal = True
    sol = solve_ivp(contact, (0., 10.), (0., launch, 0.), method="DOP853", events=leave,
                    dense_output=True, max_step=.01, rtol=1.e-11, atol=1.e-13)
    if sol.status != 1 or not -launch < sol.y[1, -1] < 0:
        raise ArithmeticError("no rebound")
    t = np.linspace(0, sol.t[-1], 4097)
    force = acceleration(*sol.sol(t))
    force /= force.max()
    dt = .001*t[1]
    peak = frequency(force, dt)
    if abs(frequency(force[::2], 2*dt)/peak - 1.) > 1.e-4:
        raise ArithmeticError("output grid too coarse")

    def strength(f):
        return f*abs(np.exp(-2j*pi*.001*f*t) @ force)

    wings = [2794, 4000, 5000] if launch == 1 else [2794]
    return peak, -sol.y[1, -1]/launch, [strength(f)/strength(peak) for f in wings]


def report(path):
    laws = {}
    for row in path.read_text(encoding="ascii").splitlines():
        midi, name, power, loss, factor, exponent = row.split()
        k = int(midi)
        if name in ("P", "L") and k in (81, 93, 98, 101):
            if float(exponent) != 0 or (k, name) in laws:
                raise ValueError("expected one constant per key and law")
            laws[k, name] = (float(power), float(loss), float(factor))

    print("key law fraction   peaks Hz       deviation %     rebound        F7 relative levels        max diff")
    for k in (81, 93, 98, 101):
        intercept, beta = REGRESSION[k]
        reference = OBSERVED.get(k, (intercept, intercept*4**beta))
        for name in ("P", "L"):
            for f in (0., .15, .30):
                a, e, lo = wall(k, 1, *laws[k, name], f)
                b, z, hi = wall(k, 4, *laws[k, name], f)
                if not f:
                    s, r = goal(k)
                    if max(abs(a/s - 1), abs(b/(s*4**r) - 1)) > 1.e-4:
                        raise ArithmeticError("R103 control mismatch")
                errors = [100*(value/ref - 1) for value, ref in zip((a, b), reference)]
                print(f"{k:3} {name:>3} {f:7.2f}  {a:7.1f} {b:7.1f}  {errors[0]:+6.2f} {errors[1]:+6.2f}"
                      f"    {e:.4f} {z:.4f}", end="")
                if k == 101:
                    levels = np.array(lo+hi)
                    largest = max(abs(levels - [.52, .25, .11, .99]))
                    print("  ", *np.round(levels, 4), "  ", round(largest, 4),
                          "pass" if largest <= .15 and max(map(abs, errors)) <= 20 else "fail")
                else:
                    print()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("calibration", type=Path)
    report(ap.parse_args().calibration)
