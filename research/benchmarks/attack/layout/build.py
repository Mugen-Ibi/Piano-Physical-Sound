"""Non-timed MSVC layout controls. Use the two archived capacity builds."""

import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
root = here.parents[3]
a, b = [root / "artifacts/architecture/capacity" / v for v in ("r39base", "r39q")]
work = root / "artifacts/rd07/layout39"
stages = ["A", "B"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def objects(d):
    eng = d / "bin/tree/engine"
    core = eng / "atelier_core.dir/Release"
    wide = eng / "atelier_wide.dir/Release"
    return [core / (n + ".obj") for n in ["piano", "cpu", "radiation", "plate"]] + [
        wide / "strings.obj",
        wide / "passive.obj",
        core / "strings.obj",
    ]


def build(out):
    for d, rev in zip([a, b], ["3433956", "9508a84"]):
        meta = json.loads((d / "build.json").read_bytes())
        assert meta["revision"].startswith(rev)
        assert meta["archive"] == sha(d / "source.tar")
        assert meta["executable"] == sha(d / "bin/Release/capacity.exe")
        src = "engine/physics/strings.cpp"
        assert (d / "tree" / src).read_bytes() == sp.check_output(
            ["git", "show", meta["revision"] + ":" + src], cwd=root
        )
    cache = (a / "bin/CMakeCache.txt").read_text()
    linker = Path(re.search("CMAKE_LINKER:FILEPATH=(.*)", cache)[1])
    env = linker.parents[6] / "Auxiliary/Build/vcvars64.bat"
    assert env.exists(), env
    result = sp.check_output(f'call "{env}" >nul && set', shell=True, text=True)
    os.environ.update(
        line.split("=", 1) for line in result.splitlines() if "=" in line and not line.startswith("=")
    )
    assert Path(shutil.which("link.exe")) == linker
    os.chdir(out)

    def compile(src, name, path, macro, *args):
        sp.run(
            [
                "cl.exe",
                "/nologo",
                "/c",
                "/O2",
                "/Ob2",
                "/EHsc",
                "/MT",
                "/fp:precise",
                "/std:c++20",
                "/permissive-",
                "/utf-8",
                "/D_MBCS",
                "/DWIN32",
                "/D_WINDOWS",
                "/DNDEBUG",
                "/I" + str(path),
                "/I" + str(path / "include"),
                "/D" + macro,
                *args,
                "/Fo" + name + ".obj",
                src,
            ],
            check=True,
        )

    def link(name, inputs, ext=".exe"):
        sp.run(
            [
                "link.exe",
                "/nologo",
                "/incremental:no",
                "/manifest:embed",
                "/subsystem:console",
                "/machine:x64",
                "/out:" + name + ext,
                "/map:" + name + ".map",
                *inputs,
                "psapi.lib",
                "kernel32.lib",
                "user32.lib",
                "gdi32.lib",
                "winspool.lib",
                "shell32.lib",
                "ole32.lib",
                "oleaut32.lib",
                "uuid.lib",
                "comdlg32.lib",
                "advapi32.lib",
            ],
            check=True,
        )

    common = objects(a)[:-1]
    probe = a / "bin/probe/capacity.dir/Release/capacity.obj"
    eng = a / "tree/engine"
    apps = a / "tree/applications"
    libs = a / "bin/tree/applications/Release"
    compile(here / "signal.cpp", "signal", eng, "CONTROL")
    compile(eng / "api/atelier.cpp", "api", eng, "ATELIER_BUILD_DLL", '/DATELIER_VERSION_TEXT="0.6.0"')
    for file in ["cli/cli", "windows/host", "session/editor", "session/performance"]:
        compile(
            apps / (file + ".cpp"),
            Path(file).name,
            eng,
            "UNICODE",
            "/D_UNICODE",
            "/D_WIN32_WINNT=0x0A00",
            "/DNOMINMAX",
            "/DWIN32_LEAN_AND_MEAN",
            "/I" + str(apps),
        )
    for k, d in zip(stages, [a, b]):
        eng = d / "tree/engine"
        compile(eng / "physics/strings.cpp", k, eng, "makeSSE=makeSSE_" + k)
        compile(here / "select.cpp", "select" + k, a / "tree/engine", "CHOICE=" + str(1 + stages.index(k)))
    for count in [64128, 64144]:
        sp.run(
            ["ml64.exe", "/nologo", "/c", f"/DPAD_COUNT={count}", f"/Fopad{count}.obj", here / "pad.asm"],
            check=True,
        )
    for k, d in zip(stages, [a, b]):
        order = [*common, objects(d)[-1]]
        pad = order + (["pad64128.obj"] if k == "A" else [])
        adjusted = order + (["pad64144.obj"] if k == "A" else [])
        for prefix, group in [("", order), ("pad", pad), ("adjusted", adjusted)]:
            link(prefix + "dll" + k, ["api.obj", *group, "/dll"], ".dll")
            link(
                prefix + "cli" + k,
                [
                    "cli.obj",
                    "host.obj",
                    "editor.obj",
                    "performance.obj",
                    *group,
                    libs / "repertoire.lib",
                    libs / "atelier_score.lib",
                    "winmm.lib",
                    "avrt.lib",
                ],
            )
        for label, inputs in [
            ("order", order),
            ("pad", pad),
            ("pair", common + ["A.obj", "B.obj", "select" + k + ".obj"]),
            ("archive", [d / "bin/tree/engine/Release/atelier_core.lib"]),
        ]:
            link(label + k, [probe, *inputs])
            link("signal" + label + k, ["signal.obj", *inputs])


if __name__ == "__main__":
    (name,) = sys.argv[1:]
    if not __debug__ or not name.isalnum():
        raise ValueError("Use the normal interpreter and one alphanumeric experiment ID")
    out = work / name
    out.mkdir(parents=True)
    build(out)
