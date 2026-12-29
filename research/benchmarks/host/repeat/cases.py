"""R41j event design. Generate and verify the same byte stream on either platform."""

from __future__ import annotations

import itertools
import math
import struct
from dataclasses import dataclass
from hashlib import sha256

from research.benchmarks.host import signals

require = signals.require
KEYS = tuple(range(21, 109))
BANDS = (KEYS[:24], KEYS[24:55], KEYS[55:])
CHORDS = ((21, 33, 40, 44), (45, 52, 60, 64), (76, 83, 93, 105), (28, 40, 57, 64, 72, 79, 87, 100))
LEVELS = (12, 48, 96, 127, 32, 80)
RATE = 48000
NOTE_ON, NOTE_OFF, CC = 1, 2, 3
U = struct.Struct("<I")
ITEM = struct.Struct("<3If")


@dataclass(frozen=True)
class Case:
    width: int
    group: str
    keys: tuple[int, ...]
    interval: int = 257
    sustain: int = 127
    shift: bool = True

    @property
    def reference(self):
        return self.group == "full"

    def segments(self):
        if self.interval == 257:
            for v in range(1, 128):
                command = [(CC, 64, self.sustain)] if v == 1 else []
                soft = (v * 13) % 128 if self.shift else 0
                command.append((CC, 67, soft))
                command.extend((NOTE_ON, k, v) for k in self.keys)
                yield f"hit{v}", self.interval, command
            up = [(NOTE_OFF, k, 0) for k in self.keys]
            if len(self.keys) == 1:
                yield "tail", 2048, up + [(CC, 64, 127)]
            else:
                for target in (127, 64, 0):
                    yield f"tail{target}", RATE, up + [(CC, 64, target)]
                    up = []
        else:
            down = self.interval * 65 // 100
            for v in LEVELS:
                command = [(CC, 64, self.sustain), (CC, 67, 0)] if v == LEVELS[0] else []
                command.extend((NOTE_ON, k, v) for k in self.keys)
                yield f"hit{v}", down, command
                yield f"lift{v}", self.interval - down, [(NOTE_OFF, k, 0) for k in self.keys]

    def calls(self):
        for label, frames, events in self.segments():
            for n in signals.blocks(frames, 512):
                yield label, n, events
                events = []


def experiments():
    for w in signals.WIDTHS:
        yield Case(w, "full", KEYS)
        yield Case(w, "no_shift", KEYS, shift=False)
        yield Case(w, "closed", KEYS, sustain=0)
        yield Case(w, "plain", KEYS, sustain=0, shift=False)
        for keys in BANDS:
            yield Case(w, "band", keys)
        for key in KEYS:
            yield Case(w, "solo", (key,))
        for gap in (4800, 9600):
            for keys in itertools.chain(((k,) for k in KEYS), CHORDS):
                yield Case(w, "release" if len(keys) == 1 else "chord", keys, gap, 0, False)


def encode():
    cases = list(experiments())
    raw = bytearray(U.pack(len(cases)))
    for c in cases:
        calls = list(c.calls())
        raw.extend(struct.pack("<3I", c.width, RATE, len(calls)))
        for label, n, events in calls:
            raw.extend(struct.pack("<2I", n, len(events)))
            for item in events:
                raw.extend(struct.pack("<3I", *item))
    return bytes(raw)


def update(h, header, items, state, pcm):
    # The number of the history in the test file is the only remapped field.
    for element in (header[4:], items, state, pcm):
        h.update(element)


def sentinels(path):
    checks = {w: sha256() for w in signals.WIDTHS}
    for (w, rate), _, header, items, state, pcm in signals.entries(path.read_bytes(), 3):
        if rate == RATE:
            update(checks[w], header, items, state, pcm)
    return {w: d.hexdigest() for w, d in checks.items()}


def capture(stream, expected):
    def take(n):
        blob = stream.read(n)
        require(len(blob) == n, "Truncated capture")
        return blob

    for idx, c in enumerate(experiments()):
        frames = events = 0
        h = sha256()
        blocks = []
        for stage, (label, n, commands) in enumerate(c.calls()):
            raw = take(signals.HEADER.size)
            require(
                signals.HEADER.unpack(raw) == (idx, stage, signals.env(0), n, len(commands), 0),
                "Header mismatch",
            )
            items = take(len(commands) * ITEM.size)
            require(items == b"".join(ITEM.pack(0, *cmd) for cmd in commands), "Immediate event mismatch")
            state = take(signals.STATE.size)
            s = signals.STATE.unpack(state)
            frames += n
            events += len(commands)
            require(
                s[:3] == (signals.STATE.size, RATE, c.width) and s[9:] == (0, frames, events), "Corrupt status"
            )
            require(all(map(math.isfinite, struct.unpack_from("<4f", state, 20))), "Nonfinite status")
            pcm = take(n * 8)
            update(h, raw, items, state, pcm)
            blocks.append((label, state, pcm))
        if c.reference:
            require(h.hexdigest() == expected[c.width], "R41d sentinel changed")
        yield c, blocks, h.hexdigest()
    require(not stream.read(1), "Trailing records")
