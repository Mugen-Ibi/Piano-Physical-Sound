"""Build the private experiment from a clean, pinned src archive on Windows."""
import argparse
import ctypes
import hashlib
import json
import os
import platform
import random
import re
import shutil
import subprocess
import time
from pathlib import Path

from plan import A0, BASE, BUILD_REPS, CPU, HERE, KERNELS, ROOT, SEED, TREE, VARIANTS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    return {p.name: sha(p) for p in sorted(HERE.iterdir())
            if p.suffix in {".py", ".cpp", ".c", ".h", ".rs"}}


def vs_environment():
    """Accept a Developer shell, or initialize the latest installed x64 tools."""
    if shutil.which("cl") and os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64":
        return
    installer = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer"
    vs = subprocess.check_output([installer / "vswhere.exe", "-latest", "-products", "*", "-requires",
                                  "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                  "installationPath", "-utf8"], encoding="utf-8").strip()
    vcvars = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
    env = subprocess.check_output(["cmd.exe", "/u", "/d", "/c", "call", vcvars, ">nul", "&&", "set"],
                                  encoding="utf-16-le")
    for line in env.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.upper() in {"PATH", "INCLUDE", "LIB", "LIBPATH", "VCTOOLSVERSION", "WINDOWSSDKVERSION"}:
            os.environ[key] = value


def prepare(work):
    if subprocess.check_output(["git", "rev-parse", A0 + ":src"], cwd=ROOT, text=True).strip() != TREE:
        raise ValueError("Pinned src tree mismatch")
    work.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "archive", "--format=tar", "--output", work / "src.tar", A0, "src"],
                   cwd=ROOT, check=True)
    subprocess.run(["tar.exe", "-xf", "src.tar"], cwd=work, check=True)
    # All generated files live next to the untouched src/ archive.
    text = (work / "src/strings.cpp").read_text(encoding="utf-8")
    begin = text.index("        float midpoint = .5f * (freeCompression + compression);")
    end = text.index("        vh -= dt * force / mass;", begin)
    (work / "a0_solve.inc").write_text(text[begin:end], encoding="utf-8", newline="\n")
    injection = "        float force = ::hammer(freeCompression, compression, compliance, dt, hysteresis, stiffnessN, power);\n"
    (work / "wide.cpp").write_text('#include "abi.h"\n' + text[:begin] + injection + text[end:],
                                   encoding="utf-8", newline="\n")
    text = (work / "src/piano.cpp").read_text(encoding="utf-8")
    begin = text.index("    void tune(", text.index("struct Passive : PassiveModes"))
    end = text.index("    bool silent()", begin)
    (work / "a0_tune.inc").write_text(text[begin:end], encoding="utf-8", newline="\n")


def compile_cmd(source, name, compiler="ms", wide=True):
    if compiler == "rust":
        return ["rustc", "--edition=2024", "--crate-type=lib", "--emit=obj", "-Copt-level=2",
                "-Ccodegen-units=1", "-Cpanic=abort", "-Ctarget-feature=+avx2,-fma,+crt-static",
                str(source), "-o", name + ".obj"]
    c = str(source).endswith(".c")
    args = ["cl" if compiler == "ms" else "clang-cl", "/nologo", "/c", "/MT", "/O2", "/Ob2",
            "/utf-8", "/fp:precise", "/DNDEBUG", "/DWIN32", "/D_WINDOWS", "/DUNICODE",
            "/D_UNICODE", "/D_WIN32_WINNT=0x0A00", "/DNOMINMAX", "/DWIN32_LEAN_AND_MEAN",
            "/I.", "/Isrc", "/I" + str(HERE), "/W4"]
    args += ["/TC", "/std:c17"] if c else ["/TP", "/std:c++20", "/EHsc", "/permissive-"]
    if wide:
        args += ["/arch:AVX2", "/DATELIER_WIDE"]
    if compiler == "cl":
        args.remove("/fp:precise")
        args += ["/clang:-fno-fast-math", "/clang:-ffp-contract=off"]
    return [*args, str(source), "/Fo" + name + ".obj"]


def inspect(work, name):
    text = subprocess.check_output(["llvm-objdump", "-dr", "--no-show-raw-insn", name + ".obj"],
                                   cwd=work, text=True)
    (work / (name + ".asm")).write_text(text, encoding="utf-8")
    op = re.findall(r"^\s*[a-f0-9]+:\s+([a-z0-9]+)\s", text, re.M)
    fma = sum(bool(re.match("vfn?m(add|sub)", s)) for s in op)
    ymm = sum("ymm" in line for line in text.splitlines())
    powf = len(re.findall(r"\bpowf\b", text))
    solver_calls = len(re.findall(r"REL32\s+hammer\b", text))
    if name == "wide-abi" and not solver_calls:
        raise RuntimeError("Substituted solver not referenced by strings")
    if not op or fma or (name.startswith("receiver") and not ymm) or (name.startswith("contact") and not powf):
        raise RuntimeError(f"Check code generation for {name}: FMA={fma}, ymm={ymm}, powf={powf}")
    return dict(obj_bytes=(work / (name + ".obj")).stat().st_size, instructions=len(op),
                stack_address_lines=sum("(%rsp" in line or "(%rbp" in line for line in text.splitlines()),
                security_cookie="__security_check_cookie" in text, solver_refs=solver_calls,
                fma=fma, ymm_lines=ymm, powf_refs=powf, call_sites=op.count("callq") + op.count("call"))


def build(work, reps):
    prepare(work)
    vs_environment()
    for option in ("CL", "_CL_", "LINK", "_LINK_"):
        os.environ.pop(option, None)
    info = dict(a0=A0, src_tree=TREE, src_tar_sha256=sha(work / "src.tar"), sources=sources(),
                python=platform.python_version(), os=platform.platform(), vc=os.environ["VCToolsVersion"],
                sdk=os.environ["WindowsSDKVersion"], host={}, build_ms={}, assembly={}, exe={})
    for key, cmd in {"clang": ["clang-cl", "--version"], "rust": ["rustc", "-vV"],
                     "msvc": ["cl"]}.items():
        result = subprocess.run(cmd, capture_output=True)
        info["host"][key] = (result.stdout + result.stderr).decode("utf-8", errors="replace").strip()
    log = (work / "commands.log").open("wb")

    def run(name, args):
        log.write((subprocess.list2cmdline(args) + "\n").encode("utf-8"))
        log.flush()
        start = time.perf_counter_ns()
        result = subprocess.run(args, cwd=work, stdout=log, stderr=subprocess.STDOUT)
        elapsed = (time.perf_counter_ns() - start) / 1e6
        if result.returncode:
            log.close()
            print((work / "commands.log").read_bytes()[-3000:].decode("utf-8", errors="replace"))
            result.check_returncode()
        info["build_ms"].setdefault(name, []).append(round(elapsed, 3))

    for name, path, wide in [("piano", "src/piano.cpp", False), ("radiation", "src/radiation.cpp", False),
                             ("sse", "src/strings.cpp", False), ("wide", "src/strings.cpp", True),
                             ("wide-abi", "wide.cpp", True), ("probe", HERE / "probe.cpp", False),
                             ("adapter", HERE / "adapter.cpp", True)]:
        run(name, compile_cmd(path, name, wide=wide))
    commands = {}
    for kind in ("receiver", "contact"):
        for candidate in KERNELS:
            compiler, _, lang = candidate.partition("-")
            source = HERE / (kind + "." + (lang or "rs"))
            name = kind + "-" + candidate
            commands[name] = compile_cmd(source, name, compiler)
    for compiler, suffix in [("ms", ""), ("cl", "-cl")]:
        name = "receiver-native" + suffix
        commands[name] = compile_cmd("src/passive.cpp", name, compiler)
    rng = random.Random(SEED)
    order = list(commands)
    for i in range(reps):
        rng.shuffle(order)
        for name in order:
            run(name, commands[name])
        print("kernel build", i + 1, "of", reps, flush=True)
    for name in [*commands, "wide", "wide-abi", "adapter"]:
        info["assembly"][name] = inspect(work, name)
    run("count-probe", compile_cmd(HERE / "probe.cpp", "count-probe", wide=False) + ["/DA02_COUNTERS"])
    run("count", compile_cmd(HERE / "count.cpp", "count"))
    run("link-count", ["link", "/nologo", "/incremental:no", "/opt:ref", "/opt:icf", "/out:count.exe",
                       "count-probe.obj", "piano.obj", "radiation.obj", "sse.obj", "wide-abi.obj",
                       "count.obj", "adapter.obj", "kernel32.lib", "psapi.lib"])
    info["exe"]["count"] = dict(bytes=(work / "count.exe").stat().st_size, sha256=sha(work / "count.exe"))
    for variant, (receiver, contact) in VARIANTS.items():
        exe = variant.replace("/", "-") + ".exe"
        wide = "wide" if contact == "inline" else "wide-abi"
        # A0 exposes the same extracted MSVC solver only for the isolated micro test.
        solver = "ms-cpp" if contact == "inline" else contact
        objects = ["probe", "piano", "radiation", "sse", wide, "receiver-" + receiver, "contact-" + solver]
        if not receiver.startswith("native"):
            objects += ["adapter"]
        run("link-" + variant, ["link", "/nologo", "/incremental:no", "/opt:ref", "/opt:icf", "/out:" + exe,
                                *(name + ".obj" for name in objects), "kernel32.lib", "psapi.lib"])
        info["exe"][variant] = dict(bytes=(work / exe).stat().st_size, sha256=sha(work / exe))
    log.close()
    (work / "build.json").write_text(json.dumps(info, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="New subdirectory below artifacts/architecture/languages")
    parser.add_argument("--quick", action="store_true", help="Compile only once (development)")
    args = parser.parse_args()
    if not re.fullmatch("[A-Za-z0-9_-]+", args.name):
        parser.error("Invalid run name")
    if not ctypes.windll.kernel32.SetProcessAffinityMask(ctypes.c_void_p(-1), ctypes.c_size_t(3 << CPU)):
        raise OSError("Cannot set build affinity")
    build(BASE / args.name, 1 if args.quick else BUILD_REPS)
