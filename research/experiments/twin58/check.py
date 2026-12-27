"""Test the offline model against its compiled inner loop and public ABI."""

import argparse
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import native as n
from research.framework import observation as obs
from research.framework import provenance as p
from research.framework import render

from .model import DIR, SUITE

RATES = (44100, 48000, 88200, 96000)
RECIPE = b"""cmake_minimum_required(VERSION 3.20)
project(CheckTwin LANGUAGES CXX)
foreach(target four eight)
  add_executable(${target} probe.cpp)
  target_compile_features(${target} PRIVATE cxx_std_20)
  target_include_directories(${target} PRIVATE "${REF}" "${REF}/include")
  if(MSVC)
    target_compile_options(${target} PRIVATE /utf-8 /fp:precise)
  else()
    target_compile_options(${target} PRIVATE -ffp-contract=off)
  endif()
endforeach()
target_compile_definitions(eight PRIVATE ATELIER_WIDE)
if(MSVC)
  target_compile_options(eight PRIVATE /arch:AVX2)
else()
  target_compile_options(eight PRIVATE -mavx2)
endif()
"""


def loop(root, out):
    sources = {"CMakeLists.txt": RECIPE, "probe.cpp": (DIR / "probe.cpp").read_bytes()}
    args = (
        root / "engines/twin",
        out,
        (*SUITE.files, __file__),
        sources,
        " ".join(map(str, RATES)).encode(),
        "R58a",
        {"four": ["four.bin"], "eight": ["eight.bin"]},
    )
    obs.run(*args, jobs=2)
    obs.verify(*args)
    left, right = [p.digest(out / f"{s}.bin") for s in ("four", "eight")]
    if left != right:
        raise ValueError("Contact order")
    print("Shared contact trace", left)


def stream(path, rate, backend, shift):
    on, off, cc = n.Event.on, n.Event.off, n.Event.cc
    events = [
        cc(0, 64, 127),
        cc(0, 67, shift),
        on(0, 29, 24),
        on(23, 36, 103),
        on(78, 40, 41),
        off(250, 36),
        off(345, 29),
        on(611, 36, 53),
        off(997, 40),
        cc(1250, 64, 71),
        cc(1300, 67, 0),
        on(1710, 40, 105),
        off(1919, 36),
        cc(2033, 64, 0),
        off(2371, 40),
    ]
    with n.Engine(path, rate, backend) as engine:
        first = engine.render(rate // 5, events)
        if not np.isfinite(first).all() or not 0 < np.max(abs(first)) < 1:
            raise ValueError("Bad buffer")
        for block in (17, 257):
            engine.reset()
            engine.render(105, events[:5])
            engine.reset()
            test = render.schedule(engine, len(first), events, chunk=block)
            if not np.array_equal(first, test):
                raise ValueError((rate, backend, shift, block, "Replay"))
        return sha256(first).hexdigest()


def check(root, out):
    files, tags = SUITE.instruments(root / "engines")
    loop(root, out)
    rows = []
    for rate in RATES:
        for backend in ("sse2", "avx2"):
            for shift in (0, 127):
                hashes = {name: stream(lib, rate, backend, shift) for name, lib in files.items()}
                if (hashes["null"] == hashes["control"]) != (shift == 0):
                    raise ValueError("Coincidence")
                if hashes["twin"] == hashes["null"]:
                    raise ValueError("Missing motion")
                rows.append({"rate": rate, "backend": backend, "shift": shift, "hashes": hashes})
    if SUITE.instruments(root / "engines")[1] != tags:
        raise ValueError("Changed engine")
    scripts = {
        Path(f).relative_to(p.ROOT).as_posix(): p.digest(f) for f in (__file__, n.__file__, render.__file__)
    }
    report = out / "replay.json"
    p.write_new(report, {"scripts": scripts, "engines": tags, "rows": rows})
    print("Checks", len(rows) * len(files), p.digest(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    check(args.root, args.out)
