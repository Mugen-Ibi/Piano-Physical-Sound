"""R46a. Isolated AVX2 string bank and four-sum instruction check, no timers."""
from collections import Counter
from pathlib import Path
import os
import re
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUT = ROOT / "artifacts/rd07/path46"
BASE = "343395634626770e59993156249754617a36f763"


def replace(s, old, new):
    if s.count(old) != 1:
        raise ValueError(old)
    return s.replace(old, new)


def patch(s):
    s = replace(s, "makeAVX(int rate)", "makeFour(int rate)")
    s = replace(s, "namespace piano::physics {", '''#include "four.h"
namespace piano::physics {''')
    s = replace(s, "across = sum(lateral) - bPickup * bv;", """__m128 sums{};
        if constexpr (impact) {
            sums = four(y.low, lateral, drive, out);
        }
        across = (impact ? simd::get(sums, 1) : sum(lateral)) - bPickup * bv;""")
    s = replace(s, "xh - sum(y)", "xh - simd::get(sums, 0)")
    s = replace(s, "sum(drive)", "(impact ? simd::get(sums, 2) : sum(drive))")
    return replace(s, "sum(out)", "(impact ? simd::get(sums, 3) : sum(out))")


def render_counts(obj):
    asm = subprocess.check_output(["llvm-objdump", "-d", "--no-show-raw-insn", obj],
                                  cwd=OUT, text=True)
    rows = {}
    for section in asm.split("Disassembly of section "):
        name = re.search(r"<\?\?\$render@(.+?)@Key@", section)
        if not name:
            continue
        key = tuple({"A@": 0, "0": 1, "1": 2, "2": 3}[t]
                    for t in name[1].split("$0")[1:])
        ops = re.findall(r"^\s*[0-9a-f]+:\s+([a-z0-9]+)", section, re.M)
        rows[key] = (len(ops), ops.count("vaddps") + ops.count("vaddss"), ops.count("vperm2f128"))
    if len(rows) != 18:
        raise ValueError(rows)
    return rows


def run():
    subprocess.run(["git", "diff", "--exit-code", BASE, "--", "engine"], cwd=ROOT, check=True)
    OUT.mkdir(exist_ok=True, parents=True)
    source = ROOT / "engine/physics/strings.cpp"
    trial = patch(source.read_text(encoding="utf8"))
    (OUT / "four.cpp").write_text(trial, encoding="utf8")
    counted = replace(trial, "makeFour(int rate)", "makeCounted(int rate)")
    counted = replace(counted, "namespace piano::physics {", "namespace piano::physics {\nunsigned reductions = 0;")
    counted = replace(counted, "sums = four(", "++reductions;\n            sums = four(")
    (OUT / "counted.cpp").write_text(counted, encoding="utf8")
    vswhere = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer/vswhere.exe"
    vs = subprocess.check_output([vswhere, "-latest", "-products", "*", "-property",
                                  "installationPath"], text=True).strip()
    setup = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    command = f'''@echo off
call "{setup}" || exit /b 1
set "TEMP=%CD%"
set "TMP=%CD%"
cl /std:c++20 /O2 /cgthreads1 /DNDEBUG /MT /EHsc /fp:precise /arch:AVX2 /DATELIER_WIDE /utf-8 /permissive- /I"{ROOT / 'engine'}" /I"{HERE}" "{source}" four.cpp counted.cpp "{HERE / 'probe.cpp'}" /Feprobe.exe || exit /b 1
probe.exe || exit /b 1
'''
    (OUT / "build.cmd").write_text(command, encoding="mbcs")
    subprocess.run(["cmd", "/d", "/c", "build.cmd"], cwd=OUT, check=True)
    assembly = subprocess.check_output(["llvm-objdump", "-d", "--no-show-raw-insn",
                                        "--disassemble-symbols=original,candidate", "probe.obj"],
                                       cwd=OUT, text=True)
    (OUT / "kernels.asm").write_text(assembly, encoding="utf8")
    for name in ("original", "candidate"):
        block = assembly.split(f"<{name}>:", 1)[1].split("retq", 1)[0]
        ops = Counter(re.findall(r"^\s*[0-9a-f]+:\s+([a-z0-9]+)", block, re.M))
        if not ops or any("fmadd" in op for op in ops):
            raise ValueError(ops)
        print(name, sum(ops.values()), dict(ops))
    base, new = render_counts("strings.obj"), render_counts("four.obj")
    print("strings loss blow : static instructions, adds, vperm2f128")
    for key in sorted(base):
        print(*key, base[key], new[key])


if __name__ == "__main__":
    run()
