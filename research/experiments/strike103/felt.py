"""Prepare the R103 rigid-target control at one velocity for all key laws."""
import argparse
from math import isclose, log
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp

from research.experiments.shock101.measure import REGRESSION, continuous


def goal(k):
    left, right = (81, 93) if k <= 93 else (93, 101)
    t = (k - left) / (right - left)
    a, b = REGRESSION[left]
    f, g = REGRESSION[right]
    return a*(f/a)**t, b + min(1., t)*(g-b)


def shape(p, loss, normalized):
    # In units of d and d/v, initial speed is one.
    def law(x, v):
        return np.maximum(x, 0)**p * np.clip(1+loss*v, .18, 1.9)

    def leave(_, y):
        return y[0]

    leave.direction = -1
    leave.terminal = True
    sol = solve_ivp(lambda t, y: (y[1], -law(*y)), (0, 16), (0, 1), events=leave,
                    method="DOP853", dense_output=True, rtol=1.e-11, atol=1.e-12, max_step=.025)
    if sol.status != 1 or not -1 < sol.y[1, -1] < 0:
        raise ArithmeticError("invalid contact")
    t = np.linspace(0, sol.t[-1], 4097)
    force = law(*sol.sol(t))

    def value(f):
        return f*abs(np.exp(-2j*np.pi*f*t) @ force)

    # 1 gram, 1 N at 1 mm, 1 m/s -> 1 ms time scale.
    peak = continuous(1, .001, 1, p, loss) * .001
    top = value(peak)
    for offset in (-1.e-4, 1.e-4):
        if top < value(peak + offset):
            raise ArithmeticError("not at a maximum")
    return peak, -sol.y[1, -1], [value(x*peak)/top for x in normalized]


def prepare(path):
    with Path(path).open("x", encoding="ascii", newline="\n") as out:
        for key in range(81, 109):
            a, b = goal(key)
            for label in "KPL":
                p = 1.24 if label == "K" else (1+b)/(1-b)
                loss = .9 if label == "L" else .03
                x = [2794/a, 4000/a, 5000/a, 2794/(a*4**b)] if key == 101 else []
                peak, rebound, relative = shape(p, loss, x)
                exponent = 2-(p+1)*(1-b)
                if label != "K" and not isclose(exponent, 0, abs_tol=1.e-12):
                    raise ArithmeticError("expected constant stiffness")
                # K = mass * factor * v^exponent in N at 1 mm.
                factor = 1000*(a/(1000*peak))**(p+1)
                print(key, label, p, loss, factor, exponent if label == "K" else 0, file=out)
                if x:
                    error = max(abs(np.asarray(relative) - [.52, .25, .11, .99]))
                    print(key, label, "peak", round(peak, 5), "e", round(rebound, 4),
                          "R", *np.round(relative, 4), "max", round(error, 4))
            if key == 98:
                ref, beta = REGRESSION[key]
                print("D7", a, b, "percent errors", *(round(100*(a/ref*v**(b-beta)-1), 3)
                                                         for v in (1, 2, 4)))
            if key == 101:
                for v in (1, 4):
                    print("F7 target", v, a*v**b, "slope", log(4**b, 4))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out")
    prepare(parser.parse_args().out)
