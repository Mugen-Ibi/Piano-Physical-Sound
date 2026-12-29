"""R60. Bounded thread-local taps for an isolated Suite instrument."""

import ctypes as ct
import math
from dataclasses import dataclass

import numpy as np

from research.experiments.listening.booth import require
from research.framework.native import Engine
from research.framework.pcm import RATE
from research.framework.render import schedule

# Flat layout mirrors the research-only native record, all indices in frames.
FORCE, SPEED, MASS, NORMAL, SLIDE = range(5, 10)
FUND = slice(10, 14)
SIDE = slice(14, 16)
HELD, MOTION, COMPRESSION, EXTRA = range(16, 20)
BEFORE = slice(5, 7)
RAIL = 7
LOSS = math.exp(-0.20 / RATE)
LEVELS = {"baseline": (0, 1), "unity": (2, 1), "foot": (1, 1), "wire": (2, LOSS), "both": (3, LOSS)}


@dataclass(frozen=True)
class Window:
    start: int
    stop: int
    wash: int
    drop: int
    until: int
    keys: tuple[int, ...]

    def plan(self, mask):
        require(
            len(self.keys) == len(set(self.keys)) == 5 and all(21 <= k <= 108 for k in self.keys), "Five keys"
        )
        require(
            0
            <= self.start
            <= min(self.wash, self.drop)
            <= max(self.wash, self.drop)
            <= self.until
            <= self.stop
            <= 3600 * RATE,
            "Invalid times",
        )
        require(0 < self.stop - self.start <= 30 * RATE, "Window length")
        return np.array(
            [self.start, self.stop, self.wash, self.drop, self.until, *self.keys, mask], dtype=np.int32
        )


@dataclass
class Recording:
    wave: np.ndarray
    channels: np.ndarray
    mix: np.ndarray
    keys: tuple[int, ...]

    @property
    def before(self):
        return self.mix[:, BEFORE]


def bindings(lib):
    raw = lib._lib
    floats = np.ctypeslib.ndpointer(np.float32, flags=("C_CONTIGUOUS", "ALIGNED", "WRITEABLE"))
    plan = np.ctypeslib.ndpointer(np.int32, flags=("C_CONTIGUOUS", "ALIGNED"), shape=(11,))
    raw.carry_begin.argtypes = [plan, ct.c_float, floats, floats]
    raw.carry_end.argtypes = []
    raw.carry_project.argtypes = [ct.c_int, floats, ct.c_int, floats]
    for call in (raw.carry_begin, raw.carry_end, raw.carry_project):
        call.restype = ct.c_int
    return raw


def capture(lib, events, window, condition, backend="auto"):
    mask, factor = LEVELS[condition]
    plan = window.plan(mask)
    size = window.stop - window.start
    voices = np.zeros((5, size, 20), dtype=np.float32)
    mix = np.full((size, 8), np.nan, dtype=np.float32)
    raw = bindings(lib)
    with Engine(lib, RATE, backend) as model:
        model.reset()
        require(all(x == 1 for x in model.parameters().values()), "Projection only for default parameters")
        require(raw.carry_begin(plan, factor, voices, mix) == 1, "Invalid tape")
        try:
            wave = schedule(model, window.stop, events)
        finally:
            count = raw.carry_end()
        state = model.state()
        require(count == state["frames"] == len(wave) and state["events"] == len(events), "Missed events")
    require(all(np.isfinite(x).all() for x in [wave, mix, voices]), "Invalid path")
    return Recording(wave, voices, mix, window.keys)


def project(lib, midi, raw):
    """Same field for isolated courses and mixed string-only null checks."""
    require(raw.ndim == 2 and raw.shape[1] == (20 if midi else 8) and 0 < len(raw) <= 30 * RATE, "Source")
    result = np.empty((len(raw), 2), dtype=np.float32)
    require(bindings(lib).carry_project(midi, raw, len(raw), result) == 1, "Projection")
    require(np.isfinite(result).all(), "Nonfinite projection")
    return result
