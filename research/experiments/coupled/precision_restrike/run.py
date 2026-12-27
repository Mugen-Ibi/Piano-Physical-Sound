"""R38i. Run as a module from repository root, on Windows x64."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from .verify import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = ROOT / "artifacts/rd07/r38e/full1/engines"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def continuation(test):
    source = test.read_text(encoding="utf8")
    assert source.count("throw std::runtime_error(") == 10
    source = source.replace("throw std::runtime_error(", 'report(wide, ')
    source = source.replace("int main() try {", "int main() try {\n    std::cout.precision(17);")
    source = source.replace("        Chunk{}.read(*bank, 2);", """        Chunk{}.read(*bank, 2);
        for(int j=0;j<2;++j)
            std::cout<<"force "<<wide<<" 51 "<<j<<" "<<bank->bridge.contact[j]/.48<<"\\n";""")
    source = source.replace(" / projection;", """ / projection;
                std::cout<<"force "<<wide<<" 37 "<<64*block+i<<" "<<force<<"\\n";""")
    source = source.replace("        if ((k == 78)", """        std::cout<<"upper "<<wide<<" "<<rate<<" "<<k<<" "<<peak<<"\\n";
        if ((k == 78)""")
    return """#include <iostream>
void report(bool wide, const char *msg){std::cout<<"fail "<<wide<<" "<<msg<<"\\n";}
""" + source


def run(name):
    if not __debug__:
        raise RuntimeError("Run without -O to check input identities")
    parent = ROOT / "artifacts/rd07/r38i"
    out = (parent / name).resolve()
    if out.parent != parent or out.exists():
        raise ValueError("Use a fresh directory name")
    out.mkdir(parents=True)
    if not ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(-1), 3):
        raise OSError("CPU affinity")
    vc = Path("C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Tools/MSVC/14.52.37025")
    kit = Path("C:/Program Files (x86)/Windows Kits/10")
    version = "10.0.26100.0"
    cl = vc / "bin/Hostx64/x64/cl.exe"
    os.environ.update(TEMP=str(out), TMP=str(out), TMPDIR=str(out))
    os.environ["PATH"] = str(cl.parent) + ";" + os.environ["PATH"]
    os.environ["INCLUDE"] = ";".join(map(str, [vc / "include"] + [
        kit / "Include" / version / i for i in ("ucrt", "um", "shared", "winrt")]))
    os.environ["LIB"] = ";".join(map(str, [vc / "lib/x64", kit / "Lib" / version / "ucrt/x64",
                                         kit / "Lib" / version / "um/x64"]))
    test = ROOT / "tests/hammer.cpp"
    checks = out / "checks.cpp"
    checks.write_text(continuation(test), encoding="utf8")
    for label in ("control", "D1", "D3", "F1", "F3"):
        d = out / label
        d.mkdir()
        base = BASE / label
        src = base / "source/engine"
        lib = base / "build/Release/atelier_core.lib"
        files = [test, lib, checks, base / "design.json", base / "model.patch",
                 HERE / "PLAN.md", HERE / "trace.cpp", HERE / "run.py", HERE / "verify.py",
                 HERE.parent / "restrike/replay.py"] + sorted(p for p in src.rglob("*") if p.is_file())

        def identity():
            return {p.relative_to(ROOT).as_posix(): digest(p) for p in files}

        start = identity()
        (d / "identity.json").write_text(json.dumps(start, indent=1))
        opts = [cl, "/nologo", "/utf-8", "/std:c++20", "/EHsc", "/MT", "/DNDEBUG", "/O2",
                "/Ob2", "/fp:precise", "/permissive-", "/I" + str(src), "/I" + str(src / "include")]
        for exe in ("hammer", "checks", "sse", "avx"):
            trace = exe in ("sse", "avx")
            extra = ["/DATELIER_WIDE", "/arch:AVX2"] if exe == "avx" else []
            if trace and label == "control":
                extra.append("/DLEGACY")
            units = [HERE / "trace.cpp"] if trace else [test if exe == "hammer" else checks, lib]
            with (d / (exe + ".build")).open("wb") as f:
                subprocess.run([*opts, *extra, *units, "/Fe:" + exe + ".exe"], cwd=d,
                               stdout=f, stderr=subprocess.STDOUT, check=True)
            file = d / (exe + (".csv" if trace else ".txt"))
            with file.open("wb") as f:
                result = subprocess.run([d / (exe + ".exe")], cwd=d, stdout=f, stderr=subprocess.STDOUT)
            if exe == "hammer":
                (d / "hammer.exit").write_text(str(result.returncode))
            if exe != "hammer" or result.returncode != 1:
                result.check_returncode()
        assert start == identity()
        print(label, "captured", flush=True)
    verify(out, save=True)


if __name__ == "__main__":
    run(sys.argv[1])
