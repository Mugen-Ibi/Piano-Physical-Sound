"""Compare mechanism states and impulses in byte-exact order on one platform (A12)."""

import argparse
import json
import os
import subprocess
import sys
import time
from array import array
from hashlib import sha256
from math import atan2, hypot, isfinite, tau
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from research.framework import variant
from research.framework.provenance import (
    build_identity,
    digest,
    environment,
    timestamp,
    write_new,
)

RATES = (44100, 48000, 88200, 96000)
BASE = "3433956"
NAMES = ("before", "after")
CASE_HZ = (
    84,
    109,
    137,
    155,
    171,
    196,
    206,
    225,
    246,
    267,
    296,
    315,
    343,
    368,
    397,
    437,
    484,
    521,
    576,
    615,
    658,
    734,
    841,
    957,
    1327,
    1489,
    1578,
    1678,
    1778,
    2111,
    2457,
    3041,
)
POLE_WORDS = 16 + 1024 * 12
KEY_WORDS = 8 + 12 + 32 + 4 * (12 + 64)
OBSERVABLES = ("pressure", "rail", "case", "caseSide", "nearL", "nearR")


def ids():
    files = [HERE / x for x in ("compare.py", "CMakeLists.txt", "probe.cpp")]
    files += [
        ROOT / x
        for x in (
            "research/framework/variant.py",
            "research/framework/provenance.py",
            "docs/architecture/frame-plan.md",
        )
    ]
    return {x.relative_to(ROOT).as_posix(): digest(x) for x in files}


def paths(root, name):
    folder = root / "build"
    binary = folder / ("Release/" + name + ".exe" if os.name == "nt" else name)
    return binary, root / (name + ".bin"), root / (name + ".txt")


def ranges(rate, word):
    yield "start", word
    word += 21 * POLE_WORDS
    yield "poles", word
    word += 88 * KEY_WORDS
    yield "keys", word
    word += len(OBSERVABLES) * (rate // 25 + rate // 100 + rate // 20 + rate // 2 + 64)
    yield "history", word


def modes(x, rate):
    # Independent float64 recurrence starting at unit displacement. The old
    # implementation must also satisfy this stability and direction check.
    worst = 0.0
    largest = 0.0
    for bank in range(21):
        start = bank * POLE_WORDS
        for lane in range(4):
            i = start + lane
            c, s, level, side = x[i : i + 16 : 4]
            radius = hypot(c, s)
            if not (0 < radius < 1 and level > 0 and abs(side) <= 1):
                raise ValueError((rate, bank, lane, "invalid pole or pickup"))
            largest = max(largest, radius)
            if bank < 8:
                hz = atan2(s, c) * rate / tau
                if abs(hz - CASE_HZ[4 * bank + lane]) > 0.002:
                    raise ValueError((rate, bank, lane, "case order", hz))
            u, v = 1.0, 0.0
            for t in range(i + 16, start + POLE_WORDS, 12):
                u, v = c * u + s * v, c * v - s * u
                worst = max(worst, abs(x[t] - v * level), abs(x[t + 4] - u), abs(x[t + 8] - v))
    # Loose numerical sanity only. It never grants tolerance in the comparison.
    if worst > 4.0e-4:
        raise ValueError((rate, "recurrence", worst))
    return {"max_state_error": worst, "max_radius": largest}


def inspect(root, name):
    binary, raw, marks = paths(root, name)
    words = array("f")
    if sys.byteorder != "little" or words.itemsize != 4:
        raise ValueError("little-endian float32 required")
    words.frombytes(raw.read_bytes())
    if not all(map(isfinite, words)):
        raise ValueError("non-finite values")
    index = []
    rows = []
    end = 0
    for rate in RATES:
        bounds = dict(ranges(rate, end))
        index.extend(f"{rate} {test} {word}" for test, word in bounds.items())
        end = bounds["history"]
        poles = words[bounds["start"] : bounds["poles"]]
        keys = words[bounds["poles"] : bounds["keys"]]
        samples = words[bounds["keys"] : end]
        if len(words) < end or any(samples[-64 * 6 :]):
            raise ValueError((rate, "truncated or nonzero reset"))
        for k in range(88):
            strikes = keys[k * KEY_WORDS + 52 : (k + 1) * KEY_WORDS]
            if any(strikes[:76]) or not all(any(strikes[i : i + 76]) for i in range(76, 304, 76)):
                raise ValueError((rate, "silent/non-silent strikes", k + 21))
        maxima = {key: max(map(abs, samples[i::6])) for i, key in enumerate(OBSERVABLES)}
        if not all(maxima.values()):
            raise ValueError((rate, "silent stream", maxima))
        sections = {
            s: sha256(block).hexdigest()
            for s, block in [("poles", poles), ("keys", keys), ("history", samples)]
        }
        rows.append(dict(rate=rate, end=end, sections=sections, maxima=maxima, **modes(poles, rate)))
    if len(words) != end or marks.read_text(encoding="ascii").splitlines() != index:
        raise ValueError("unexpected probe layout")
    return {
        "binary": build_identity(binary),
        "words": end,
        "fields": rows,
        "trace": digest(raw),
        "index": digest(marks),
    }


def result(root):
    start = json.loads((root / "start.json").read_bytes())
    if ids() != start["fixtures"]:
        raise ValueError("probe source changed")
    trials = {}
    for name in NAMES:
        if variant.files(root / "material" / name / "engine") != start["materials"][name]["inputs"]:
            raise ValueError(f"changed engine {name}")
        trials[name] = inspect(root, name)
    _, p, _ = paths(root, "before")
    _, q, _ = paths(root, "after")
    a, b = p.read_bytes(), q.read_bytes()
    first = (
        next((i // 4 for i, (u, v) in enumerate(zip(a, b, strict=True)) if u != v), None) if a != b else None
    )
    diffs = []
    for old, new in zip(*(row["fields"] for row in trials.values()), strict=True):
        diffs.extend([old["rate"], k] for k, v in old["sections"].items() if v != new["sections"][k])
    return {
        "schema": 1,
        "start": digest(root / "start.json"),
        "build_log": digest(root / "build.log"),
        "trials": trials,
        "first_word": first,
        "changed": diffs,
        "equal": a == b,
    }


def acquire(root, target):
    root.mkdir(parents=True)
    material = {}
    for name, rev in zip(NAMES, (BASE, target), strict=True):
        folder = root / "material" / name
        material[name] = dict(**variant.checkout(rev, folder), inputs=variant.files(folder / "engine"))
    if material["before"]["engine_tree"] == material["after"]["engine_tree"]:
        raise ValueError("expected a distinct candidate")
    configure = ["cmake", "-S", str(HERE), "-B", "build", "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt":
        configure.extend(["-A", "x64"])
    commands = [configure, ["cmake", "--build", "build", "--config", "Release", "-j", "2"]]
    write_new(
        root / "start.json",
        {
            "schema": 1,
            "time": timestamp(),
            "system": environment(),
            "fixtures": ids(),
            "materials": material,
            "commands": commands,
        },
    )
    with (root / "build.log").open("xb") as log:
        for args in commands:
            subprocess.run(args, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
    for name in NAMES:
        binary, raw, marks = paths(root, name)
        with marks.open("xb") as stream:
            subprocess.run([str(binary), str(raw)], cwd=root, stdout=stream, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--candidate")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.directory.resolve()
    begin = time.monotonic()
    if args.candidate:
        acquire(root, args.candidate)
    proof = result(root)
    filename = root / "proof.json"
    if args.verify:
        if proof != json.loads(filename.read_bytes()):
            raise ValueError("recomputed proof changed")
    else:
        write_new(filename, proof)
        write_new(root / "finish.json", {"proof": digest(filename), "seconds": time.monotonic() - begin})
    if digest(filename) != json.loads((root / "finish.json").read_bytes())["proof"]:
        raise ValueError("proof identity changed")
    if not proof["equal"]:
        raise SystemExit(f"Changed sections {proof['changed']} starting at word {proof['first_word']}")
    print("exact words", proof["trials"]["before"]["words"], "proof", digest(filename))


if __name__ == "__main__":
    main()
