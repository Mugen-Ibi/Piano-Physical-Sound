"""Deterministic, sample-timed workloads. All durations are in frames."""
import math
from typing import NamedTuple

RATES = (44100, 48000, 88200, 96000)
BLOCKS = (32, 64, 128, 192, 256, 512, 1024)
SUITES = ("compat", "daily", "grid", "long", "cache")


class Case(NamedTuple):
    mode: str
    rate: int
    block: int
    keys: int | None
    blocks: int
    kib: int = 0

    @property
    def frames(self):
        return self.block * self.blocks


def cases(suite, echo_frames):
    if suite == "compat":
        # Full-engine subset of benchmarks/snapshot.py.
        for rate in RATES:
            for mode, keys in (("chord", 1), ("chord", 16), ("wet", 32), ("wet", 64),
                               ("chord", 88), ("moving", 8)):
                for block in BLOCKS if mode == "moving" else (64,):
                    yield Case(mode, rate, block, keys, math.ceil(.75 * rate / block))
    elif suite == "daily":
        for mode, keys in (("chord", 0), ("chord", 1), ("moving", 8), ("half", 16),
                           ("wet", 32), ("chord", 64), ("chord", 88)):
            yield Case(mode, 48000, 64, keys, 1536)
        yield Case("chord", 96000, 32, 0, 3072)
        yield Case("chord", 96000, 32, 88, 3072)
        yield Case("rapid", 96000, 64, 1, 1536)
    elif suite == "grid":
        for rate in RATES:
            # Equal durations across all block sizes, including 192.
            frames = math.ceil(1.5 * rate / 3072) * 3072
            for block in BLOCKS:
                for mode, keys in (("moving", 8), ("chord", 88)):
                    yield Case(mode, rate, block, keys, frames // block)
        for keys in (1, 8, 16, 32, 64, 88):
            for mode in ("chord", "half", "wet", "rapid"):
                yield Case(mode, 48000, 64, keys, 1536)
        yield Case("burst", 96000, 32, 88, 3072)
    elif suite == "long":
        yield Case("echo", 48000, 64, None, math.ceil(echo_frames / 64))
        yield Case("moving", 48000, 64, 8, 90000)
        yield Case("repeat", 96000, 64, 88, 90000)
    elif suite == "cache":
        for keys in (8, 88):
            for kib in (0, 256, 2048, 32768):
                yield Case("chord", 48000, 64, keys, 384, kib)
    else:
        raise ValueError(suite)


def events(case, echo):
    mode, rate, _, keys, _, _ = case

    def note(i):
        return 21 + (37 * i) % 88

    if mode == "echo":
        yield from echo
    elif mode == "moving":
        for i, t in enumerate(range(0, case.frames, rate // 20)):
            if i >= 4:
                yield t, 0, note((i - 4) % keys), 0
            yield t, 2, 64, 60 + (i * 7) % 25
            yield t, 2, 67, (i % 5) * 30
            yield t, 2, 66, 127 if i % 11 < 3 else 0
            yield t, 1, note(i % keys), 72 + i % 31
    elif mode in ("rapid", "burst", "repeat"):
        period = rate // {"rapid": 20, "burst": 1000, "repeat": 2}[mode]
        for t in range(0, case.frames, period):
            for i in range(keys):
                yield t, 1, note(i), 82
            off = t + 3 * period // 4
            if off < case.frames:
                for i in range(keys):
                    yield off, 0, note(i), 0
    else:
        if mode in ("wet", "half"):
            yield 0, 2, 64, 127 if mode == "wet" else 64
        elif mode != "chord":
            raise ValueError(mode)
        for i in range(keys):
            yield 0, 1, note(i), 82
