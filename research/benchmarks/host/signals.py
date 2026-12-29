"""Run one ABI 1 engine per host, compare exact caller state and stereo IEEE-754 bits."""

from __future__ import annotations

import itertools
import os
import struct
import subprocess
from collections import Counter
from hashlib import sha256
from pathlib import Path

from research.framework import provenance as ledger

HERE = Path(__file__).resolve().parent
RATES = (44100, 48000, 88200, 96000)
WIDTHS = (1, 2)
SIZES = (32, 64, 128, 192, 256, 512, 1024)
NOTES = (1, 8, 16, 32, 64, 88)
TRANSITION = (193, 1, 31, 65, 97, 7, 17, 64)
NAMES = {1: "transition", 2: "scheduled", 3: "decay", 4: "prelude"}
HEADER = struct.Struct("<6I")
STATE = struct.Struct("<10I2Q")


def require(value, message):
    if not value:
        raise ValueError(message)


def build(root: Path, include: Path) -> Path:
    folder = root.resolve()
    folder.mkdir(parents=True)
    setup = [
        "cmake",
        "-S",
        str(HERE),
        "-B",
        "build",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DATELIER_INCLUDE=" + str(include.resolve()),
    ]
    if os.name == "nt":
        setup += ["-A", "x64"]
    commands = [setup, ["cmake", "--build", "build", "--config", "Release", "--target", "host_probe"]]
    with (folder / "build.log").open("xb") as log:
        for cmd in commands:
            subprocess.run(cmd, cwd=folder, check=True, stdout=log, stderr=subprocess.STDOUT)
    binary = executable(folder)
    ledger.write_new(
        folder / "compiled.json",
        {
            "commands": commands,
            "program": ledger.build_identity(binary),
            "source": sources(),
            "abi": ledger.digest(include / "atelier/atelier.h"),
        },
    )
    return binary


def executable(folder):
    return folder / "build" / ("Release/host_probe.exe" if os.name == "nt" else "host_probe")


def sources():
    return {n: ledger.digest(HERE / n) for n in ("contract.cpp", "CMakeLists.txt", "signals.py")}


def env(i):
    return 0x1F80 | ((i & 3) << 13) | (0x40 if i & 4 else 0) | (0x8000 if i & 8 else 0)


def blocks(total, size):
    return (size,) * (total // size) + ((total % size,) if total % size else ())


def schedule(suite):
    """The reference schema does not derive lengths, ordering or FP transitions from the output."""
    if suite == 1:
        for w, a, b, split in itertools.product(WIDTHS, range(16), range(16), (False, True)):
            yield (w, a, b, split), TRANSITION
    elif suite == 2:
        for case in itertools.product(WIDTHS, RATES, SIZES, NOTES):
            yield case, blocks(4097, case[2])
    elif suite == 3:
        for w, hz in itertools.product(WIDTHS, RATES):
            yield (w, hz), (257,) * 127 + blocks(hz, 512) * 3
    elif suite == 4:
        for case in itertools.product(WIDTHS, range(16), range(16)):
            yield case, (65, 193, 97, 129, 64, 257, 127, 97)
    else:
        raise ValueError("Unknown suite")


def entries(data, suite):
    stream = memoryview(data)
    pos = 0
    inputs = {}

    def take(size):
        nonlocal pos
        chunk = stream[pos : pos + size]
        require(len(chunk) == size, "Truncated record")
        pos += size
        return chunk

    for index, (case, lengths) in enumerate(schedule(suite)):
        frames = events = 0
        chord = []
        for ordinal, n in enumerate(lengths):
            preamble = take(HEADER.size)
            history, stage, mxcsr, length, immediate, scheduled = HEADER.unpack(preamble)
            require((history, stage, length) == (index, ordinal, n), "Incorrect call order or length")
            if suite == 1:
                width, a, b, split = case
                if stage in (6, 7):
                    frames = events = 0
                rate = 48000 if stage == 7 else 96000
                require(mxcsr == env(a if split and stage != 2 else b), "Incorrect transition")
                require(not scheduled and immediate == (4, 12, 0, 0, 7, 5, 4, 4)[stage], "Immediate events")
            elif suite == 4:
                width, a, b = case
                rate = 96000
                if stage == 7:
                    frames = events = 0
                require(mxcsr == env((a, a, b, b, a, b, a, b)[stage]), "Incorrect prelude transition")
                require(not immediate and scheduled == (0, 4, 4, 0, 2, 3, 0, 2)[stage], "Prelude events")
            else:
                width, rate = case[:2]
                require(mxcsr == env(0), "Unexpected FP environment")
                require(not (immediate if suite == 2 else scheduled), "Unexpected event mode")
            items = take((immediate + scheduled) * 16)
            if suite == 2:
                for offset, kind, key, value in struct.iter_unpack("<4I", items):
                    require(offset < n, "Event outside buffer")
                    chord.append((frames + offset, kind, key, value))
            if suite == 3 and ordinal < 127:
                # Also check the actual strike stream, including all keys and every velocity.
                notes = list(struct.iter_unpack("<3If", items))
                require(
                    len(notes) == 89 + (ordinal == 0)
                    and notes[-88:] == [(0, 1, k, ordinal + 1) for k in range(21, 109)],
                    "Strike coverage",
                )
            state = take(STATE.size)
            status = STATE.unpack(state)
            frames += n
            events += immediate + scheduled
            require(status[:3] == (STATE.size, rate, width) and status[9:] == (0, frames, events), "State ABI")
            samples = take(8 * n)
            yield case, ordinal, preamble, items, state, samples
        if suite == 2:
            size = case[-1]
            require(
                events == 12 + 9 * size and chord == inputs.setdefault(size, chord),
                "Changed chord between rates, widths or partitions",
            )
    require(pos == len(stream), "Trailing record")


def category(suite, case):
    if suite == 1:
        w, a, b, split = case
        delta = "fixed" if a == b else ("flags" if a % 4 == b % 4 else "round")
        return f"{w}/{'split' if split else 'strike'}/{delta}"
    if suite == 4:
        w, a, b = case
        return f"{w}/{a % 4}-{b % 4}"
    return f"{case[0]}/{case[1]}"


def first_word(x, y):
    for i, (a, b) in enumerate(zip(x.cast("I"), y.cast("I"), strict=True)):
        if a != b:
            return [i, f"{a:08x}", f"{b:08x}"]
    raise ValueError("No difference")


def compare(suite, a, b):
    groups, first = {}, {}
    histories = set()
    inputs, state, stereo = sha256(), sha256(), sha256()
    for lhs, rhs in zip(entries(a, suite), entries(b, suite), strict=True):
        case, stage, header, items, status, samples = lhs
        require(lhs[:4] == rhs[:4], "Different test input")
        target = category(suite, case)
        stats = groups.setdefault(target, Counter(calls=0, frames=0, events=0, state=0, output=0))
        stats.update(calls=1, frames=len(samples) // 8, events=len(items) // 16)
        histories.add(case)
        inputs.update(header)
        inputs.update(items)
        state.update(rhs[4])
        stereo.update(rhs[5])
        for field, old, new in (("state", status, rhs[4]), ("output", samples, rhs[5])):
            if old != new:
                stats[field] += 1
                key = target + "/" + field
                if key not in first:
                    first[key] = [list(case), stage, *first_word(old, new)]
    require(len(histories) == {1: 1024, 2: 336, 3: 8, 4: 512}[suite], "Incomplete histories")
    require((a == b) == (not first), "Unreported differences")
    return {
        "histories": len(histories),
        "groups": groups,
        "first_difference": first,
        "bytes": len(b),
        "sha256": sha256(b).hexdigest(),
        "input": inputs.hexdigest(),
        "state": state.hexdigest(),
        "stereo": stereo.hexdigest(),
    }


def run(program, library, suite):
    return subprocess.check_output([program.resolve(), library.resolve(), str(suite)], timeout=600)
