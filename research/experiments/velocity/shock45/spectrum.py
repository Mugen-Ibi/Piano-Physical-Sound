"""Rigid hammer reference and acceleration residual shock spectrum in SI units."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import minimize_scalar
from scipy.special import roots_legendre

LOW, HIGH = 20.0, 16000.0


@dataclass(frozen=True)
class Hammer:
    kg: float
    stiffness: float
    exponent: float
    hysteresis: float

    def __post_init__(self):
        if (
            not np.isfinite((self.kg, self.stiffness, self.exponent, self.hysteresis)).all()
            or self.exponent < 1
            or min(self.kg, self.stiffness) <= 0
            or self.hysteresis < 0
        ):
            raise ValueError("Invalid hammer")

    def travel(self, speed):
        if not np.isfinite(speed) or speed <= 0:
            raise ValueError("Invalid speed")
        n = 1 + self.exponent
        return (500 * n * self.kg * speed**2 / self.stiffness) ** (1 / n) / 1000


def solve(hammer, speed):
    """Scale position by the elastic travel, time by a/v and energy by Mv²/2."""
    a = hammer.travel(speed)
    p, h = hammer.exponent, hammer.hysteresis * speed

    def rhs(t, y):
        pressure = (p + 1) * max(0.0, y[0]) ** p
        gain = min(1.9, max(0.18, 1 + h * y[1]))
        return y[1], -0.5 * pressure * gain, pressure * (gain - 1) * y[1]

    def leave(t, y):
        return y[0]

    leave.terminal = True
    leave.direction = -1

    def turn(t, y):
        return y[1]

    ans = solve_ivp(
        rhs,
        (0, 10),
        (0.0, 1.0, 0.0),
        method="DOP853",
        rtol=2e-11,
        atol=2e-13,
        dense_output=True,
        events=(leave, turn),
        max_step=0.125,
    )
    if not ans.success or len(ans.t_events[0]) != 1 or len(ans.t_events[1]) != 1:
        raise ValueError("No single impact")
    exit_time = float(ans.t_events[0][0])
    duration = exit_time * a / speed
    _, z, dissipated = ans.y_events[0][0]
    work = ans.y[1] ** 2 + np.maximum(ans.y[0], 0) ** (p + 1) + ans.y[2]
    error = float(max(abs(work - 1).max(), abs(z * z + dissipated - 1)))
    if z >= 0 or z < -1 - 1e-8 or error > 1e-7 or dissipated < -1e-10:
        raise ValueError("Invalid energy or rebound")

    def force(relative):
        y = ans.sol(relative * exit_time)
        return hammer.stiffness * (np.maximum(y[0], 0) * a * 1000) ** p * np.clip(1 + h * y[1], 0.18, 1.9)

    optimum = minimize_scalar(
        lambda x: -force(x), bounds=(0.0, 1.0), method="bounded", options={"xatol": 1e-11}
    )
    if not optimum.success:
        raise ValueError("Missing force maximum")
    answer = {
        "rebound": float(-z),
        "impulse_Ns": float(hammer.kg * speed * (1 - z)),
        "peak_N": float(-optimum.fun),
        "compression_m": float(a * ans.y_events[1][0, 0]),
        "duration_s": float(duration),
        "loss_fraction": float(dissipated),
        "residual": error,
    }
    return answer, force


@lru_cache(maxsize=6)
def quadrature(n):
    x, w = roots_legendre(n)
    return 0.5 * (x + 1), 0.5 * w


def transform(t, impulses, freq):
    # R_a times a constant mass. The modulus is applied to the amplitude, not its square.
    w = 2 * np.pi * np.asarray(freq, float)
    return w * abs(np.exp(-1j * w[..., None] * t) @ impulses)


def peak(t, impulses, step=25):
    if (
        np.shape(t) != np.shape(impulses)
        or len(t) < 2
        or np.ndim(t) != 1
        or not np.isfinite([t, impulses]).all()
        or not np.all(np.diff(t) > 0)
        or np.min(impulses) < 0
        or np.sum(impulses) <= 0
        or not 0 < step <= 100
    ):
        raise ValueError("Invalid force samples")
    grid = np.r_[np.arange(LOW, HIGH, step), HIGH]
    values = transform(t, impulses, grid)
    i = int(values.argmax())
    if i in (0, len(grid) - 1):
        return float(grid[i]), float(values[i]), True
    result = minimize_scalar(
        lambda f: -transform(t, impulses, f),
        bounds=(grid[i - 1], grid[i + 1]),
        method="bounded",
        options={"xatol": 1.0e-7},
    )
    if not result.success or not np.isfinite(result.x):
        raise ValueError("No spectrum maximum")
    if -result.fun < values[i]:
        return float(grid[i]), float(values[i]), False
    return float(result.x), float(-result.fun), False


def continuous(hammer, speed):
    record, force = solve(hammer, speed)
    duration = record["duration_s"]

    def results(n, step):
        relative, weights = quadrature(n)
        t = relative * duration
        pulses = force(relative) * weights * duration
        return peak(t, pulses, step), float(pulses.sum() / record["impulse_Ns"] - 1)

    (h1, r1, b1), e1 = results(96, 50)
    (h2, r2, b2), e2 = results(192, 25)
    df, dr = abs(h1 - h2), abs(r1 / r2 - 1)
    return record | {
        "hz": h2,
        "amplitude_N": r2,
        "limit": record["peak_N"] >= 950,
        "coarse_hz": h1,
        "coarse_N": r1,
        "band_edge": b1 or b2,
        "dr": dr,
        "df": df,
        "integral_rel": [e1, e2],
        "hold": b1 or b2 or df > 0.5 or dr > 0.001,
    }


def sampled(rate, speed, kg, force, end):
    f = np.asarray(force, dtype=float)
    if not np.isfinite(end) or end >= 0 or not np.isfinite(f).all() or f[-1] != 0 or np.max(f) > 950:
        raise ValueError("Invalid release or force bound")
    hz, amplitude, boundary = peak(np.arange(len(f)) / rate, f / rate)
    impulse = float(f.sum() / rate)
    return {
        "hz": hz,
        "amplitude_N": amplitude,
        "band_edge": boundary,
        "impulse_Ns": impulse,
        "momentum_error": float(impulse / (kg * (speed - end)) - 1),
        "peak_N": float(f.max()),
        "limit": bool(f.max() >= 950),
        "rebound": float(-end / speed),
        "samples": int(np.sum(f > 0)),
    }
