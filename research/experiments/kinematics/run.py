"""From the repository root: python -B path/to/run.py NEW_DIR"""

import sys
from pathlib import Path
import subprocess as sp
import json
import hashlib

sys.path.insert(0, str(Path.cwd()))
from research.framework.variant import checkout, patch, git, Edit

here = Path(__file__).resolve().parent
rev = "28792b5ffb145f3fac45e0058b59114240f156fc"
path = "physics/strings.cpp"
mid = [
    Edit(path, "compliance = dt * dt / felt.mass;", "compliance = .5f * dt * dt / felt.mass;"),
    Edit(
        path,
        "vh -= dt * force / felt.mass;\n        xh += vh * dt;",
        "float initialV = vh;\n        vh -= dt * force / felt.mass;\n        xh += .5f * (initialV + vh) * dt;",
    ),
]
observe = [
    Edit(
        path,
        "struct Key {",
        "struct Key;\nvoid before(Key&,float,float);\nvoid after(Key&,float);\nstruct Key {",
    ),
    Edit(
        path,
        "const float force = solveContact(input);",
        "const float force = solveContact(input);\n        before(*this,force,freeCompression);",
    ),
    Edit(
        path,
        "compression = xh - sum(y) - bShape * bx;",
        "compression = xh - sum(y) - bShape * bx;\n            after(*this,push);",
    ),
]
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


manifest = {"inputs": {f: sha(here / f) for f in ["run.py", "probe.cpp", "summary.py", "plan.md"]}}
for name, edits in [("end", []), ("mid", mid)]:
    d = out / name
    d.mkdir()
    manifest[name] = checkout(rev, d)
    eng = d / "engine"
    (d / "change.patch").write_text(patch(eng, edits), encoding="utf8")
    (d / "hammer.cpp").write_bytes(git("show", rev + ":tests/hammer.cpp"))
    (d / "probe.cpp").write_bytes((here / "probe.cpp").read_bytes())
    # Observe a separate copy, keeping hammer_test free of probes.
    (d / "observed.cpp").write_bytes((eng / path).read_bytes())
    patch(d, [Edit("observed.cpp", e.before, e.after) for e in observe])
    (eng / "CMakeLists.txt").open("a").write("""
add_executable(hammer_test ../hammer.cpp)
atelier_native(hammer_test)
target_link_libraries(hammer_test PRIVATE atelier_core)
add_executable(probe ../probe.cpp)
atelier_native(probe)
""")

    def run(*cmd, check=True):
        with (d / "build.log").open("ab") as log:
            return sp.run(cmd, cwd=d, stdout=log, stderr=sp.STDOUT, check=check)

    run("cmake", "-S", "engine", "-B", "build", "-A", "x64")
    run("cmake", "--build", "build", "--config", "Release", "--target", "hammer_test", "probe", "-j", "2")
    exe = d / "build/Release"
    reg = sp.run([exe / "hammer_test.exe"], cwd=d, stdout=sp.PIPE, stderr=sp.STDOUT)
    manifest[name].update(hammer_exit=reg.returncode, hammer_log=reg.stdout.decode())
    run(exe / "probe.exe")
    manifest[name]["sha256"] = {
        f: sha(d / f)
        for f in [
            "change.patch",
            "hammer.cpp",
            "observed.cpp",
            "records.csv",
            "force.bin",
            "build/Release/probe.exe",
            "build/Release/hammer_test.exe",
        ]
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
sp.run([sys.executable, "-B", here / "summary.py", out], check=True)
