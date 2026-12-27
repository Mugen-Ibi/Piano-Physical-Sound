"""R47a. Narrow-band bridge coupling with independent loss and energy ledgers."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.linalg import expm, solve_continuous_lyapunov, solve_discrete_lyapunov

TIMES = (0, 20, 200, 220, 400, 420, 600)
RATES = (44100, 48000, 88200, 96000)
WINDOWS = ((0, 20), (20, 200), (220, 400), (420, 600))
SPREAD = (-12.5, 0.0, 12.5)
CONDITIONS = {
    "main": None,
    "tuned": None,
    "nominal": (0.0, 0.0, 1.0),
    "flat": (-100.0, 0.0, 1.0),
    "sharp": (190.0, 0.0, 1.0),
    "offset": (50.0, 0.0, 1.0),
    "spread": (50.0, 1.0, 1.0),
    "half": (50.0, 1.0, 0.5),
    "double": (50.0, 1.0, 2.0),
}
TOL = 1e-8


def require(ok, label):
    if not ok:
        raise ValueError(label)


def length_ratio(b, ratio):
    """L / L_tail under equal tension, bending rigidity and linear density."""
    require(np.isfinite(b) and b >= 0 and np.all(np.isfinite(ratio)) and np.all(ratio > 0), "invalid scale")
    r2 = ratio**2 * (1 + b)
    return np.sqrt(2 * r2 / (1 + np.sqrt(1 + 4 * b * r2)))


@dataclass(frozen=True)
class System:
    hz: np.ndarray
    rates: np.ndarray
    port: np.ndarray
    reference: float

    def diagonal(self):
        n = len(self.hz)
        require(
            n in (3, 6)
            and all(v.shape == (n,) and np.isfinite(v).all() for v in (self.hz, self.rates, self.port)),
            "finite triads required",
        )
        require(
            np.all((self.hz > 0) & (self.hz <= 16000))
            and np.all(self.rates > 0)
            and 0 < self.reference <= 16000,
            "invalid frequency or attenuation",
        )
        # Removing a common carrier preserves |z|^2 and |c.T @ z|^2.
        return -self.rates - 2j * np.pi * (self.hz - self.reference)

    def initial(self):
        state = np.zeros(len(self.hz), complex)
        state[:3] = 1j / np.sqrt(3)
        return state


def course(note, arm):
    """The parent parameters come from the native instrument, not recordings."""
    f, b, fn, loss, bridge = (note[k] for k in ("f", "b", "fn", "wire", "bridge"))
    require(
        bridge > 0 and loss > 0 and b >= 0 and 0 < f < fn and note["strings"] == 3 and note["n"] == 2,
        "native design",
    )
    hz = fn * np.exp2(np.array([note[f"wire{j}"] for j in (1, 2, 3)]) / 1200)
    rates = np.full(3, loss, dtype=float)
    port = np.full(3, np.sqrt(bridge / 3))
    if arm != "main":
        if arm == "tuned":
            tails = np.full(3, fn, dtype=float)
            factor = 1.0
        else:
            cents, spread, factor = CONDITIONS[arm]
            tails = 2 * f * np.exp2((cents + spread * np.asarray(SPREAD)) / 1200)
        q = length_ratio(b, tails / f)
        scale = q * (1 + b * q * q) / (1 + 4 * b)
        return System(np.r_[hz, tails], np.r_[rates, factor * rates], np.r_[port, port * np.sqrt(scale)], fn)
    return System(hz, rates, port, fn)


def continuous(system):
    c = np.outer(system.port, system.port)
    a = np.diag(system.diagonal()) - c
    return a, 2 * c, 2 * np.diag(system.rates)


def discrete(system, rate):
    require(rate >= 2 * max(system.hz), "undersampling")
    d = np.exp(system.diagonal() / rate)
    c = system.port
    gain = c @ c

    def projection(factor):
        if gain == 0:
            return np.zeros((len(c), len(c)))
        return np.outer(c, c) * (-np.expm1(-factor * gain / rate) / gain)

    advance = (np.eye(len(c)) - projection(1)) * d[None, :]
    board = d.conj()[:, None] * projection(2) * d[None, :]
    wire = np.diag(-np.expm1(-2 * system.rates / rate))
    return advance, board, wire


def quadratic(x, mat):
    return float(np.real(np.vdot(x, mat @ x)))


def integrate(system, rate=None):
    """Loss of one unit of initial transverse energy. Solve the two channels separately."""
    if rate is None:
        a, board, wire = continuous(system)
        gram = [solve_continuous_lyapunov(a.conj().T, -m.astype(complex)) for m in (board, wire)]

        def transfer(ms):
            return expm(a * (ms * 0.001))
    else:
        a, board, wire = discrete(system, rate)
        gram = [solve_discrete_lyapunov(a.conj().T, m.astype(complex), method="direct") for m in (board, wire)]

        def transfer(ms):
            frames, remainder = divmod(ms * rate, 1000)
            require(remainder == 0, "snapshot is not on a sample")
            return np.linalg.matrix_power(a, frames)

    z = system.initial()
    require(max(np.max(abs(g - g.conj().T)) for g in gram) <= TOL, "non-Hermitian integral")
    initial = [quadratic(z, g) for g in gram]
    require(abs(sum(initial) - 1) <= TOL, "lost energy over infinite horizon")
    snapshots = {}
    last = (1.0, 0.0, 0.0)
    for ms in TIMES:
        state = transfer(ms) @ z
        output, friction = [v - quadratic(state, g) for v, g in zip(initial, gram, strict=True)]
        main = float(np.vdot(state[:3], state[:3]).real)
        tail = float(np.vdot(state[3:], state[3:]).real)
        energy = main + tail
        residual = abs(1 - energy - output - friction)
        require(
            np.isfinite([main, tail, output, friction]).all()
            and residual <= TOL
            and energy <= last[0] + TOL
            and output >= last[1] - TOL
            and friction >= last[2] - TOL,
            ("nonpassive response", ms, rate, residual),
        )
        snapshots[ms] = (main, tail, output, friction, residual)
        last = (energy, output, friction)
    return snapshots


def measure(system, rate=None):
    s = integrate(system, rate)
    windows = {f"{lo}-{hi}": s[hi][2] - s[lo][2] for lo, hi in WINDOWS}
    require(min(windows.values()) > 0, "no measurable board flow")
    return {"flow": windows, "state": {str(ms): list(row) for ms, row in s.items()}}
