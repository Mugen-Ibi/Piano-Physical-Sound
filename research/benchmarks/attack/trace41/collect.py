"""R41k. Build observer, validate against R41d, and run donor controls."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import struct
import subprocess

from research.benchmarks.host import signals
from research.framework import provenance as ledger, variant

HERE = Path(__file__).resolve().parent
ROOT = ledger.ROOT / "artifacts/rd07/trace41"
REV = "343395634626770e59993156249754617a36f763"
PRIOR = {
    "win": "d4b4a3ec322aad0b9294750e881e13ac9ad6d08b1b649e5621396fe592648db2",
    "linux": "e02bd66184908352f5d25b9a7fe856d63bc4b3283e7556d2c05203eb193ee375",
}
OS = "win" if os.name == "nt" else "linux"
STEPS = 127 * 257 + 5 * 512
require = signals.require
sha = ledger.digest
write = ledger.write_new


def load(path):
    return json.loads(path.read_bytes())


def source(path):
    return path.read_text(encoding="utf8")


def replace(s, anchor, edit):
    require(s.count(anchor) == 1, anchor)
    return s.replace(anchor, edit)


def changes():
    def change(old, new):
        return variant.Edit("physics/strings.cpp", old, new)

    ns = "namespace piano::physics {"
    include = '#include "atelier/atelier.h"'
    step = "        const float push = impact ? hammer<S, uniform>() : 0.f;"
    anchor = "            motion += (travel - motion) * (90 * dt);"
    block = "        bridge.reset(n);"
    return [
        variant.Edit("api/atelier.cpp", include, include + "\n" + source(HERE / "capture.inc")),
        change(ns, ns + """
namespace trace41 {
void begin(int);
float record(int, int, const Contact &, float, float, float);
void emit(int, int, float, float, float);
}"""),
        change("    float hammer() {", "    float hammer(int frame) {"),
        change("const float force = solveContact(input);",
               "const float force = trace41::record(midi, frame, input, solveContact(input), xh, vh);"),
        change("float step(float damper,", "float step(int frame, float damper,"),
        change(step, step.replace("hammer<S, uniform>()", "hammer<S, uniform>(frame)")),
        change("(loss, field.contact[i], field.upper[i])\n                            :",
               "(i, loss, field.contact[i], field.upper[i])\n                            :"),
        *[change(a, a.replace(">(", ">(i, ")) for a in (
            "step<S, false, Loss::none>(0, field.contact[i], field.upper[i])",
            "step<S, false>(loss, field.contact[i], field.upper[i])",
            "step<S, true, phase, blow == Blow::uniform>(loss, field.contact[i], field.upper[i])",
            "step<S, false, phase>(loss, field.contact[i], field.upper[i])",
        )],
        change(anchor, anchor + "\n            trace41::emit(midi, i, a, across, bridgeDrive);"),
        change(block, block + "\n        trace41::begin(n);"),
    ]


def driver():
    s = source(signals.HERE / "contract.cpp")
    s = replace(s, "struct Library {", source(HERE / "host.inc") + "\nstruct Library {")
    s = replace(s, "#undef ATELIER_SYMBOL", """#undef ATELIER_SYMBOL
    tracehost::Begin prepare = get<tracehost::Begin>("trace41Begin");
    tracehost::Read capture = get<tracehost::Read>("trace41Read");""")
    call = "        ok(api.process(engine, pcm.data(), n, scheduled.data(), U(scheduled.size())));"
    s = replace(s, call, "        tracehost::before(api.prepare, phase, n);\n" + call +
                "\n        tracehost::after(api.capture, phase, n);")
    s = replace(s, "U index = 0;", "tracehost::init(suite == 4);\n    U index = 0;")
    s = replace(s, "} else if (suite == 4) {", "} else if (suite == 0) {")
    s = replace(s, "decay(api, index++, backend, rate);",
                "if (rate == 48000) decay(api, index, backend, rate);\n                    ++index;")
    s = replace(s, "_mm_setcsr(saved);", "tracehost::finish();\n    _mm_setcsr(saved);")
    return {"contract.cpp": s, "CMakeLists.txt": source(signals.HERE / "CMakeLists.txt")}


def prior(osname):
    path = ROOT.parent / f"contract41/{osname}1/run/3-base.bin"
    require(sha(path) == PRIOR[osname], "R41d changed")
    out = bytearray()
    for (width, hz), _, *parts in signals.entries(path.read_bytes(), 3):
        if hz == 48000:
            for part in parts:
                out.extend(part)
    return bytes(out)


def parts(raw):
    pos = 0
    for (width, hz), lengths in signals.schedule(3):
        if hz != 48000:
            continue
        for stage, n in enumerate(lengths):
            idx, phase, csr, frames, immediate, scheduled = signals.HEADER.unpack_from(raw, pos)
            require((idx, phase, csr, frames) == (4 * width - 3, stage, 0x1f80, n), "bad record")
            start = pos + 80 + 16 * (immediate + scheduled)
            yield width, raw[pos:start], raw[start:start + 8 * n]
            pos = start + 8 * n
    require(pos == len(raw), "size")


def sources():
    return dict(revision=REV, host=signals.sources(), prior=PRIOR, files={
        n: sha(HERE / n) for n in ("plan.md", "collect.py", "capture.inc", "host.inc")})


def paths(folder, osname):
    return (folder / ("build/Release/atelier_engine.dll" if osname == "win" else "build/libatelier_engine.so"),
            folder / ("host/Release/host_probe.exe" if osname == "win" else "host/host_probe"))


def build(folder):
    folder.mkdir(parents=True)
    tmp = folder / "tmp"
    tmp.mkdir()
    for k in ("TMPDIR", "TMP", "TEMP"):
        os.environ[k] = str(tmp)
    ref = prior(OS)
    origin = variant.checkout(REV, folder / "source")
    patch = variant.patch(folder / "source/engine", changes())
    (folder / "model.patch").write_bytes(patch.encode())
    (folder / "driver").mkdir()
    for n, data in driver().items():
        (folder / "driver" / n).write_bytes(data.encode())
    (folder / "baseline.bin").write_bytes(ref)
    jobs = []
    for src, dst, name, flag in (
        ("source/engine", "build", "atelier_engine", "-DATELIER_BUILD_SHARED=ON"),
        ("driver", "host", "host_probe", "-DATELIER_INCLUDE=" + str(folder / "source/engine/include")),
    ):
        jobs += [
            ["cmake", "-S", src, "-B", dst, "-DCMAKE_BUILD_TYPE=Release", flag] +
            (["-A", "x64"] if OS == "win" else []),
            ["cmake", "--build", dst, "--config", "Release", "--target", name, "-j", "1"],
        ]
    write(folder / "start.json", dict(inputs=sources(), origin=origin, jobs=jobs, env=ledger.environment(),
          patch=sha(folder / "model.patch"), engine=variant.files(folder / "source/engine")))
    with (folder / "build.log").open("xb") as f:
        for cmd in jobs:
            subprocess.run(cmd, cwd=folder, stdout=f, stderr=subprocess.STDOUT, check=True)
    lib, host = paths(folder, OS)
    write(folder / "compiled.json", dict(start=sha(folder / "start.json"), lib=ledger.build_identity(lib),
          host=ledger.build_identity(host)))


def verify_build(folder, osname):
    s = load(folder / "start.json")
    c = load(folder / "compiled.json")
    lib, host = paths(folder, osname)
    require(s["inputs"] == sources() and s["origin"]["commit"] == REV and
            s["engine"] == variant.files(folder / "source/engine") and
            s["patch"] == sha(folder / "model.patch") and c["start"] == sha(folder / "start.json") and
            all((folder / "driver" / n).read_bytes() == v.encode() for n, v in driver().items()) and
            sha(host) == c["host"]["sha256"] and sha(lib) == c["lib"]["sha256"], "build mismatch")
    require((folder / "baseline.bin").read_bytes() == prior(osname), "wrong reference")


def evidence(folder, osname, mode):
    verify_build(folder, osname)
    run = folder / mode
    names = ["abi.bin", "stderr.log"]
    raw = (run / "abi.bin").read_bytes()
    baseline = (folder / "baseline.bin").read_bytes()
    if mode == "control":
        names.append("observed.bin")
        require((run / "observed.bin").stat().st_size == STEPS * 88 * 56 * 2 and
                not (run / "stderr.log").stat().st_size, "trace shape/log")
    else:
        names.append("donor.bin")
        require([s for _, s, _ in parts(raw)] == [s for _, s, _ in parts(baseline)], "ABI state change")
    if mode in ("control", "self"):
        require(raw == baseline, "observer changed ABI or PCM")
    return dict(compiled=sha(folder / "compiled.json"), files={n: sha(run / n) for n in names})


def verify(folder, osname, mode="control"):
    result = evidence(folder, osname, mode)
    require(result == load(folder / mode / "done.json"), "evidence changed")
    return result


def observe(folder, mode):
    verify_build(folder, OS)
    lib, host = paths(folder, OS)
    run = folder / mode
    if mode == "control":
        run.mkdir()
    else:
        verify(folder, OS)
        require((run / "donor.bin").stat().st_size == (STEPS + 1) * 8, "donor shape")
    with (run / "abi.bin").open("xb") as out, (run / "stderr.log").open("xb") as log:
        subprocess.run([host, lib, "3" if mode == "control" else "4"], stdout=out, stderr=log,
                       cwd=run, check=True)
    write(run / "done.json", evidence(folder, OS, mode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("mode", choices=["build", "control", "self", "cross", "verify"])
    args = parser.parse_args()
    folder = ledger.location(args.name, ROOT) / OS
    if args.mode == "build":
        build(folder)
    elif args.mode != "verify":
        observe(folder, args.mode)
    if args.mode != "build":
        print(verify(folder, OS, "control" if args.mode == "verify" else args.mode))
