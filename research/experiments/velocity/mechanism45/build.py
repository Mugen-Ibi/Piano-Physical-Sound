"""Run from the repository root with python -B -m research.experiments.velocity.mechanism45.build RUN."""
from pathlib import Path
import re
import subprocess
import sys

from research.framework import variant
from research.framework.provenance import ROOT, digest, write_new
from ..weak import models

HERE = Path(__file__).resolve().parent
BASE = ROOT / "artifacts/rd07/mechanism45"
SOURCE = "343395634626770e59993156249754617a36f763"


def directory(run):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", run):
        raise ValueError("Use a fresh run name")
    return BASE / run


def instrument(engine):
    header = (engine / "include/atelier/piano.h").read_text(encoding="utf8")
    body = (engine / "piano.cpp").read_text(encoding="utf8")
    # Reuse all original state updates. Give the observer its own type so the
    # original library's Piano is linked and rendered in the same process.
    declaration = header[header.index("class Piano {"):]
    source = "namespace piano {\n" + declaration + "\n" + body
    source = source.replace("Piano", "Probe").replace("available(", "probeAvailable(")
    for old, new in (
        ("makeAVX(rate)", "makeProbeAVX(rate)"),
        ("m->action.strike(k, speed);", "trace45.speed = speed; m->action.strike(k, speed);"),
        ("action.addNearField(z.left, z.right);",
         "trace45.split(z, action, drive, {path.pressure, path.railSide, path.caseMid, path.caseSide}, "
         "force45[i], params);"),
    ):
        source = variant.Edit("piano.cpp", old, new).apply(source)
    return source


def force_tap(engine):
    source = (engine / "physics/strings.cpp").read_text(encoding="utf8")
    for old, new in (
        ("makeAVX(int rate)", "makeProbeAVX(int rate)"),
        ("namespace piano::physics {", """namespace piano::physics {
BridgeField::Buffer force45;
static float *base45;"""),
        ("bridge.reset(n);", "bridge.reset(n); base45 = bridge.contact.data(); force45.fill(0);"),
        ("load += push * contactGain;", "force45.at(&load - base45) += push; load += push * contactGain;"),
    ):
        source = variant.Edit("physics/strings.cpp", old, new).apply(source)
    return source


def inputs():
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in
            [HERE / n for n in ("plan.md", "CMakeLists.txt", "build.py", "probe.cpp")] +
            [Path(m.__file__) for m in (models, models.prior, variant)]}


def build(run):
    if models.SOURCE != SOURCE:
        raise ValueError("Unexpected parent")
    root = directory(run)
    root.mkdir(parents=True)
    dependencies = inputs()
    for name in ("control", "curve"):
        folder = root / name
        source = folder / "source"
        commit = variant.checkout(SOURCE, source)
        engine = source / "engine"
        diff = variant.patch(engine, models.edits(name))
        (folder / "change.patch").write_text(diff, encoding="utf8", newline="\n")
        (folder / "instrument.inc").write_text(instrument(engine), encoding="utf8", newline="\n")
        (folder / "force.cpp").write_text(force_tap(engine), encoding="utf8", newline="\n")
        commands = [
            ["cmake", "-S", str(HERE), "-B", ".", "-A", "x64", "-DATELIER_BUILD_SHARED=OFF"],
            ["cmake", "--build", ".", "--config", "Release", "--target", "probe", "-j", "2"],
            [str(folder / "Release/probe.exe")],
        ]
        with (folder / "build.log").open("xb") as log:
            for cmd in commands:
                subprocess.run(cmd, cwd=folder, check=True, stdout=log, stderr=subprocess.STDOUT)
        if dependencies != inputs():
            raise ValueError("Build dependencies changed")
        files = {f: digest(folder / f) for f in
                 ("instrument.inc", "force.cpp", "change.patch", "Release/probe.exe", "trace.bin")}
        write_new(folder / "manifest.json", dict(inputs=dependencies, git=commit, files=files, commands=commands,
                                                 engine=variant.files(engine), model=name))
        print(name, files["trace.bin"], flush=True)


if __name__ == "__main__":
    build(sys.argv[1])
