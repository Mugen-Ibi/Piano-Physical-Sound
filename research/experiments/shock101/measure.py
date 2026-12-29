"""R101. Compare D action impact spectra with the actual Atelier contact law.

Input is the CSV written by wall.cpp. See plan.md for the fixture and scope.
"""
import argparse
import csv
import itertools
import math
from pathlib import Path

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import minimize_scalar

# Selected regression anchors only. Russell & Rossing (1998), p. 971,
# Table I, voiced D action. Keys below are MIDI, not hammer numbers.
REGRESSION = {21: (763.2, .41), 57: (755.6, .46), 69: (827.1, .46),
              81: (992.6, .48), 93: (1147., .50), 98: (1261.9, .64), 101: (1306.9, .62)}
OBSERVED = {21: (775., 1370.), 101: (1300., 3038.)}
SPEEDS = (1, 2, 4)
RATES = (48000, 96000, 384000, 1536000)


def frequency(force, dt):
    """Maximize f |F(f)|. Search all lobes up to 20 kHz, refine the winner."""
    if (not np.isfinite(force).all() or min(force) < 0 or max(force) >= 950
            or not max(force) > 0 or not (0 < dt <= 1/48000)):
        raise ValueError("invalid impulse")
    size = 1 << (16 * len(force) - 1).bit_length()
    f = np.fft.rfftfreq(size, dt)
    y = f * abs(np.fft.rfft(force, size))
    last = np.searchsorted(f, 20000)
    i = int(np.argmax(y[:last]))
    if not 0 < i < last - 1:
        raise ValueError("no interior peak")
    angle = -2j * math.pi * dt * np.arange(len(force))
    result = minimize_scalar(lambda x: -x * abs(np.dot(force, np.exp(angle * x))),
                             bounds=(f[i-1], f[i+1]), method="bounded")
    if not result.success:
        raise ArithmeticError("peak refinement failed")
    return result.x


def continuous(launch, mass, strength, power, hysteresis):
    """Dimensionless DOP853 solution independent of the discrete contact solver."""
    distance = (mass * launch**2 / (strength * 1000**power)) ** (1/(1+power))
    scale = distance / launch

    def law(x, speed):
        return np.maximum(x, 0)**power * np.clip(1 + hysteresis * launch * speed, .18, 1.9)

    def separation(t, y):
        return y[0]

    separation.direction = -1
    separation.terminal = True
    sol = solve_ivp(lambda t, y: (y[1], -law(*y)), (0, 20), (0, 1), method="DOP853",
                    events=separation, dense_output=True, max_step=.04, rtol=1.e-11, atol=1.e-13)
    if not sol.success or sol.status != 1 or not -1 < sol.y[1, -1] < 0:
        raise ArithmeticError("failed to rebound")
    samples = 4096
    dt = sol.t[-1] * scale / samples
    x, v = sol.sol(np.linspace(0, sol.t[-1], samples + 1))
    force = mass * launch / scale * law(x, v)
    peak = frequency(force, dt)
    if abs(frequency(force[::2], 2*dt) / peak - 1) > 1.e-4:
        raise ArithmeticError("output sampling did not converge")
    return peak


def read(path):
    pressures = {}
    cases = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as data:
        reader = csv.reader(data)
        if next(reader, [])[:4] != ["midi", "speed", "bare", "rate"]:
            raise ValueError("unrecognized driver output")
        for row in reader:
            key, speed, bare, rate = map(int, row[:4])
            command, *material = map(float, row[4:10])
            force = np.asarray(row[10:], dtype=np.float64)
            tag = key, speed, bare
            if (not 1 <= command <= 127 or not all(math.isfinite(x) and x > 0 for x in material)
                    or abs(material[0] - speed) > 2.01e-6 or rate not in RATES
                    or pressures.setdefault(tag, material) != material or (tag, rate) in cases):
                raise ValueError(f"invalid condition {tag}, {rate}")
            if not 1 < force.sum() / (rate * material[0] * material[1]) < 2:
                raise ValueError("no rebound or net energy gain")
            cases[tag, rate] = frequency(force, 1/rate)
    expected = set(itertools.product(REGRESSION, SPEEDS, (0, 1)))
    if set(cases) != set(itertools.product(expected, RATES)):
        raise ValueError("unexpected or missing cases")
    exact = {tag: continuous(*mat) for tag, mat in pressures.items()}
    errors = {r: max(abs(cases[tag, r]/exact[tag] - 1) for tag in exact) for r in RATES}
    if errors[max(RATES)] >= .01:
        raise ArithmeticError(f"finest grid not within 1% {errors}")
    return cases, exact, errors


def summary(path):
    cases, exact, errors = read(path)
    for rate, d in errors.items():
        print(f"Max frequency error vs ODE at {rate} Hz = {100*d:.4f}%")
    print("MIDI   1 2 4 m/s [Hz]   regression error [%]   b   b-ref   b(bare)   48kHz at 1/4")
    passed = []
    for key, (a, b) in REGRESSION.items():
        f = [exact[key, v, 0] for v in SPEEDS]
        shifts = [peak / (a*v**b) - 1 for v, peak in zip(SPEEDS, f)]
        beta = math.log(f[-1]/f[0], 4)
        bare = math.log(exact[key, 4, 1]/exact[key, 1, 1], 4)
        at_48 = [cases[(key, v, 0), 48000] for v in (1, 4)]
        print(key, *(round(p, 1) for p in f), *(round(100*d, 1) for d in shifts),
              round(beta, 4), round(beta-b, 4), round(bare, 4), *map(round, at_48))
        if key >= 81 and beta - b <= -.15 and shifts[0] >= .2:
            passed.append(key)
    for key, obs in OBSERVED.items():
        print("Vs reported hits", key, *(round(100*(exact[key,v,0]/p-1), 2)
                                        for v,p in zip((1,4), obs)))
    print(f"Joint condition {passed}, {len(passed)} of 4")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    summary(parser.parse_args().csv)
