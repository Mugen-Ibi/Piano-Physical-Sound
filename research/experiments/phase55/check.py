"""Observe R55a without changing its build. Test the new single-hit header separately."""

from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import native, observation, render
from research.framework import provenance as p

from .model import FILES, HERE, SUITE, base

A1 = p.ROOT / "artifacts/rd07/r55/a1"
RATES = (44100, 48000, 88200, 96000)
CMAKE = b"""cmake_minimum_required(VERSION 3.20)
project(Phase LANGUAGES CXX)
foreach(name queue shift)
  add_executable(${name} probe.cpp)
  target_compile_features(${name} PRIVATE cxx_std_20)
  target_compile_options(${name} PRIVATE $<$<CXX_COMPILER_ID:MSVC>:/utf-8>)
  target_include_directories(${name} PRIVATE "${REF}" "${REF}/include")
endforeach()
target_compile_definitions(shift PRIVATE MOVED)
"""


def run(out):
    out = Path(out)
    out.mkdir(parents=True)
    engines = A1 / "engines"
    paths = {n: base.SUITE.inspect(engines, n)[0] for n in ("control", "noiseOnly", "lag")}
    header = (engines / "control/source/engine" / base.ACTION).read_text(encoding="utf8")
    for edit in SUITE.edits("sameHiss"):
        header = edit.apply(header)
    src = {"CMakeLists.txt": CMAKE, "probe.cpp": (HERE / "probe.cpp").read_bytes(), "shift.h": header.encode()}
    args = (
        engines / "noiseOnly",
        out / "probe",
        (*FILES, __file__, native.__file__, render.__file__),
        src,
        " ".join(map(str, RATES)).encode(),
        "R55g",
        {"queue": ["queue.txt"], "shift": ["shift.txt"]},
    )
    observation.run(*args, jobs=2)
    observation.verify(*args)
    rows = []
    for name, path in paths.items():
        for rate in RATES:
            on, off = native.Event.on, native.Event.off
            events = [on(0, k, 30) for k in (54, 60, 90)] + [off(12, 60), on(29, 60, 40), off(63, 54)]
            with native.Engine(path, rate, "avx2") as engine:
                ref = engine.render(rate // 12, events)
                engine.reset()
                engine.render(2, events[:3])
                engine.reset()
                replay = engine.render(len(ref), events)
                if not np.array_equal(ref, replay) or not np.isfinite(ref).all() or not np.any(ref):
                    raise ValueError((name, rate, "reset"))
                for size in (17, 257):
                    engine.reset()
                    x = render.schedule(engine, len(ref), events, chunk=size)
                    rows.append(
                        [
                            name,
                            rate,
                            size,
                            float(np.max(np.abs(ref - x))),
                            sha256(ref).hexdigest(),
                            sha256(x).hexdigest(),
                        ]
                    )
    p.write_new(out / "blocks.json", {"engines": {n: p.digest(v) for n, v in paths.items()}, "rows": rows})
    print("maximum split error", max(r[3] for r in rows))
