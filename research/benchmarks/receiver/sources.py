"""Regenerate A10 variants in clean directories. Never run a compiler or a native probe."""
import difflib
import importlib.util
import json
import os
import runpy
import shutil
import subprocess
import sys
from types import SimpleNamespace

from archive import HERE, ROOT, WORK, digest, verify


class SourceReady(Exception):
    pass


def before_cmake(cmd, **kwargs):
    assert cmd[0] == "cmake"
    raise SourceReady


def generate(folder, output, entry):
    spec = importlib.util.spec_from_file_location("build", folder / "build.py")
    build = importlib.util.module_from_spec(spec)
    sys.modules["build"] = build
    spec.loader.exec_module(build)
    assert build.R == ROOT and build.L == folder
    # Only the lab's CMake calls go through this instance. The frozen tail helper
    # still runs git archive, tar, the patch restorer and a10.py check.
    build.subprocess = SimpleNamespace(run=before_cmake, STDOUT=subprocess.STDOUT,
                                       check_output=subprocess.check_output)
    try:
        getattr(build, entry)(output)
    except SourceReady:
        return build
    raise RuntimeError("Expected a stop before compilation")


def verify_variant(data, name, output, versions):
    manifest = json.loads(data[name + "/identity.json"])
    for version in versions:
        prefix = f"{name}/{version}/engine/"
        expected = {k.removeprefix(prefix): h for k, h in manifest.items() if k.startswith(prefix)}
        engine = output / version / "engine"
        actual = {p.relative_to(engine).as_posix(): digest(p.read_bytes())
                  for p in engine.rglob("*") if p.is_file()}
        assert len(expected) == 42 and actual == expected, prefix
    for key, expected in manifest.items():
        rel = key.removeprefix(name + "/")
        if rel.endswith((".diff", "engine.tar", "a10.py", "audit-local.py", "audit-phase.py",
                         "restore-phase.py", "restore-local.py")):
            verify(output / rel, expected)
    # Generate only the input matrix. a10.lock() would also require native files.
    command = "import a10; a10.check_static(); a10.dump(a10.D/'inputs.json',a10.checked())"
    assert not (output / "A10/inputs.json").exists()
    subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", command], cwd=output, check=True)
    assert (output / "A10/inputs.json").read_bytes() == data[name + "/A10/inputs.json"]
    print(name, "4 x 42 engine files, drivers, inputs and patches match", flush=True)


def regenerate(b, cd, scratch):
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    sys.path[:0] = [str(ROOT), str(WORK)]
    r = WORK / "lab" / scratch.name
    first = generate(WORK / "lab", r, "build")
    verify_variant(b, "r1", r, first.V)
    # Independently regenerate phase.diff using the pre-lab edit list.
    phase = runpy.run_path(str(HERE / "snapshot/phase.py.in"))
    engine = scratch / "phase/engine"
    shutil.copytree(r / "base/engine", engine)
    assert phase["v"].patch(engine, phase["edits"]).encode() == b["phase.diff"]
    c = WORK / (scratch.name + "-c")
    second = generate(WORK, c, "setup")
    verify_variant(cd, "c1", c, second.V)
    import direct
    direct.check_d()
    # The original d1 build also copies DLLs from c1. Recreate the source part
    # only, including the two direct patches and the modified audit driver.
    d = scratch / "d1"
    for version in direct.V:
        source = "phase" if version == "direct" else version
        shutil.copytree(c / source / "engine", d / version / "engine")
    for rel in ("engine.tar", "clock36.diff", "phase.diff", "probe.py"):
        shutil.copyfile(c / rel, d / rel)
    for rel in ("a10.py", "A10/audit-local.py"):
        (d / rel).parent.mkdir(exist_ok=True)
        (d / rel).write_text((c / rel).read_text(encoding="utf8").replace("route", "direct"), encoding="utf8")
    passive = d / "direct/engine/physics/passive.cpp"
    revised = direct.specialized(passive.read_text(encoding="utf8"))
    passive.write_text(revised, encoding="utf8", newline="\n")
    for version, filename in [("base", "direct.diff"), ("phase", "specialization.diff")]:
        with (d / filename).open("x", encoding="utf8", newline="\n") as out:
            for path in sorted((d / "direct/engine").rglob("*")):
                if path.is_file():
                    rel = path.relative_to(d / "direct").as_posix()
                    old = (d / version / rel).read_text(encoding="utf8")
                    new = path.read_text(encoding="utf8")
                    out.writelines(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                                       "a/" + rel, "b/" + rel))
    verify_variant(cd, "d1", d, direct.V)
