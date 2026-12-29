"""Generate isolated AVX2, AVX512-VL256 and traversal-counter copies of the A03 host."""

from __future__ import annotations

import json
import re
import runpy
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REG = HERE.parent / "register46"
FRAME = HERE.parent / "frame46"
CAP = HERE.parents[1] / "capacity"
ROOT = HERE.parents[3]
sys.path[:0] = [str(HERE.parent), str(REG), str(FRAME), str(ROOT)]
import capacity_pairs as capture

from research.framework import provenance as p
from research.framework import variant


# These analyzers were used on the original 4 objects. Keep their symbol readers separate.
# A03 and R41 both expose a top-level "build". Retain their module identities
# without modifying either pinned reader or the host program.
def register_reader():
    path = sys.path[:]
    capacity_build = sys.modules.pop("build")
    try:
        reader = runpy.run_path(str(REG / "study.py"))
        if Path(sys.modules["build"].__file__).resolve() != HERE.parent / "next/build.py":
            raise ImportError("Expected R41 builder")
        return reader
    finally:
        sys.modules["build"] = capacity_build
        sys.path[:] = path


register = register_reader()
frame = runpy.run_path(str(FRAME / "study.py"))
require = capture.require
read = capture.read
PARENTS = {
    "original": "343395634626770e59993156249754617a36f763",
    "prediction": "1d437408060a9b0af9cbca1a450e9843f223a85b",
}
ARMS = ("base", "vl", "meter")
INSPECT = {"original": {"base": "base", "vl": "vl"}, "prediction": {"base": "local", "vl": "localvl"}}
NAME = "R46e"
FIELD = ("steps", "groups", "contact_steps", "contact_groups")
UNIFORM = frame["UNIFORM"]
GIT_SOURCE = "engine/physics/strings.cpp"


def material():
    inputs = [
        *map(Path, (p.__file__, variant.__file__, __file__)),
        CAP / "capacity.cpp",
        *(HERE / n for n in ("plan.md", "coverage.h", "CMakeLists.txt", "study.py", "test_coverage.py")),
        *(FRAME / n for n in ("frame.py", "listing.py", "study.py", "plan.md")),
        *(REG / n for n in ("static_sites.py", "study.py", "gate.h")),
        HERE.parent / "sustain41/source.py",
    ]
    return {
        "id": NAME,
        "revisions": PARENTS,
        "capacity": capture.script_ids(),
        "sources": {f.relative_to(ROOT).as_posix(): p.digest(f) for f in inputs},
        "prior": frame["STATIC"],
        "R46c": register["scripts"](),
    }


def gate():
    old = (REG / "gate.h").read_text(encoding="utf8")
    i = old.index("    std::printf(")
    j = old.index("    return (wide", i)
    return old[:i].replace(
        "static bool canCompare()",
        "static unsigned ecx46, ebx46;\nstatic unsigned long long state46;\nstatic bool canCompare()",
    ) + ("    ecx46 = flags; ebx46 = wide; state46 = state;\n" + old[j:])


def edit(text, anchor, after):
    return variant.Edit("experiment", anchor, after).apply(text)


def host(counted):
    code = (CAP / "capacity.cpp").read_text(encoding="utf8")
    main = "int main(int argc, char **argv) {"
    code = edit(code, main, '#include "gate.h"\n' + main + "\n    if (!canCompare()) return 77;")
    tail = '    report("done", done);'
    code = edit(code, tail, tail + '\n    std::printf(",\\"isa\\":[%u,%u,%llu]", ecx46, ebx46, state46);')
    if not counted:
        return code
    marker = "    for (int j = 0; j < blocks; ++j) {"
    code = edit(
        code,
        marker,
        marker
        + "\n        coverage46::begin(j, events.empty() ? -1 : events.front().frame, rate, block, blocks);",
    )
    return '#include "coverage.h"\n' + edit(code, tail, tail + "\n    coverage46::emit();")


def strings(text):
    marker = "            float a;\n            if constexpr (phase == Loss::general)"
    update = """#ifdef ATELIER_WIDE
            coverage46::sample(S, int(phase), int(blow), count, bool(contact));
#endif
"""
    return '#include "../../coverage.h"\n' + edit(text, marker, update + marker)


def cmake(source):
    first = "add_library(atelier_wide OBJECT physics/strings.cpp physics/passive.cpp)"
    target = """add_library(atelier_passive46 OBJECT physics/passive.cpp)
atelier_native(atelier_passive46)
target_compile_definitions(atelier_passive46 PRIVATE ATELIER_WIDE)
target_compile_options(atelier_passive46 PRIVATE /arch:AVX2)
add_library(atelier_wide OBJECT physics/strings.cpp)"""
    code = edit(source, first, target)
    code = edit(
        code,
        "  target_compile_options(atelier_wide PRIVATE /arch:AVX2)",
        """  if(BANK STREQUAL "vl")
    target_compile_options(atelier_wide PRIVATE /arch:AVX512 /vlen=256 /cgthreads1)
  else()
    target_compile_options(atelier_wide PRIVATE /arch:AVX2 /cgthreads1)
  endif()""",
    )
    return edit(
        code,
        "  $<TARGET_OBJECTS:atelier_wide>)",
        "  $<TARGET_OBJECTS:atelier_wide> $<TARGET_OBJECTS:atelier_passive46>)",
    )


def source_files(folder, parent, arm):
    engine = folder / "engine"
    base = (engine / "CMakeLists.txt").read_text(encoding="utf8")
    updates = [variant.Edit("CMakeLists.txt", base, cmake(base))]
    if arm == "meter":
        raw = (folder / GIT_SOURCE).read_text(encoding="utf8")
        updates.append(variant.Edit("physics/strings.cpp", raw, strings(raw)))
    (folder / "source.patch").write_bytes(variant.patch(engine, updates).encode())
    (folder / "gate.h").write_bytes(gate().encode())
    (folder / "capacity.cpp").write_bytes(host(arm == "meter").encode())
    for f in ("CMakeLists.txt", "coverage.h"):
        shutil.copyfile(HERE / f, folder / f)
    return tree(folder)


def tree(folder):
    return variant.files(folder / "engine") | {
        "../" + n: p.digest(folder / n)
        for n in ("CMakeLists.txt", "coverage.h", "capacity.cpp", "gate.h", "source.patch")
    }


def binary(folder):
    return folder / "build/Release/capacity.exe"


def commands(folder, arm):
    return [
        ["cmake", "-S", ".", "-B", "build", "-A", "x64", "-DBANK=" + arm],
        ["cmake", "--build", "build", "--config", "Release", "--target", "capacity", "-j", "2"],
    ]


def compile_one(root, parent, arm):
    folder = root / parent / arm
    folder.mkdir(parents=True)
    origin = variant.checkout(PARENTS[parent], folder)
    original = variant.files(folder / "engine")
    if parent == "prediction":
        identity = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-B",
                    "-X",
                    "utf8",
                    HERE.parent / "sustain41/source.py",
                    "verify",
                    PARENTS[parent],
                ],
                cwd=ROOT,
            )
        )
        require(
            identity["revision"] == PARENTS[parent] and identity["base"] == PARENTS["original"], "Local source"
        )
    inputs = source_files(folder, parent, arm)
    cmd = commands(folder, arm)
    details = {
        "source": origin,
        "time": p.timestamp(),
        "arm": arm,
        "parent": parent,
        "original": original,
        "files": inputs,
        "commands": cmd,
        "study": p.digest(root / "start.json"),
    }
    p.write_new(folder / "start.json", details)
    start = time.monotonic()
    with (folder / "build.log").open("xb") as stream:
        for c in cmd:
            subprocess.run(c, cwd=folder, stdout=stream, stderr=subprocess.STDOUT, check=True)
    end = time.monotonic()
    require(
        not re.search(rb"\b(?:D9002|D9025|D9024)\b", (folder / "build.log").read_bytes()), "compiler warning"
    )
    p.write_new(
        folder / "built.json",
        {
            "seconds": end - start,
            "start": p.digest(folder / "start.json"),
            "end": p.timestamp(),
            "program": p.build_identity(binary(folder)),
            "log": p.digest(folder / "build.log"),
        },
    )
    print("build", parent, arm, round(end - start, 3), flush=True)


def flags(folder, project):
    d = (
        (folder / "build/engine" / (project + ".dir") / "Release")
        if project != "capacity"
        else folder / "build/capacity.dir/Release"
    )
    path = d / (project + ".tlog") / "CL.command.1.tlog"
    lines = path.read_text(encoding="utf16").splitlines()
    return path, [x for x in lines if x.strip() and not x.startswith("^")]


def abi(folder, arm):
    require(arm in ARMS, "arm")
    info = {}
    for label in ("atelier_core", "capacity", "atelier_passive46", "atelier_wide"):
        log, commands = flags(folder, label)
        require(commands, f"Missing compiler command {label}")
        if label in ("atelier_wide", "atelier_passive46"):
            register["verify_flags"](commands, label == "atelier_wide" and arm == "vl")
        else:
            for command in commands:
                opts = command.lower().split()
                require(
                    "/o2" in opts
                    and "/fp:precise" in opts
                    and not any(x.startswith(("/arch:avx", "/vlen")) for x in opts),
                    "Changed baseline ISA",
                )
        info[label] = p.digest(log)
    return info


def inspect(root, parent, arm):
    folder = root / parent / arm
    old, end = (read(folder / n) for n in ("start.json", "built.json"))
    exe = binary(folder)
    require(
        old["arm"] == arm
        and old["parent"] == parent
        and old["commands"] == commands(folder, arm)
        and end["program"] == p.build_identity(exe)
        and end["start"] == p.digest(folder / "start.json")
        and old["source"]["commit"] == PARENTS[parent]
        and old["study"] == p.digest(root / "start.json")
        and old["files"] == tree(folder)
        and end["log"] == p.digest(folder / "build.log"),
        "Broken build",
    )
    require(
        (folder / "capacity.cpp").read_bytes() == host(arm == "meter").encode()
        and (folder / "gate.h").read_bytes() == gate().encode(),
        "Different observer",
    )
    if arm != "meter":
        require(old["original"]["physics/strings.cpp"] == old["files"]["physics/strings.cpp"], "Changed bank")
    info = abi(folder, arm)
    return {
        "executable": p.digest(exe),
        "build": p.digest(folder / "built.json"),
        "compiler": info,
        "seconds": end["seconds"],
        "observed": end["program"]["observed_cmake"],
    }


def compare_object(folder, name, previous, diag):
    (obj,) = (folder / "build/engine/atelier_wide.dir/Release").glob("*.obj")
    code = register["disassemble"](shutil.which("llvm-objdump"), obj)
    text = code.decode("utf8")
    measures = register["sites"].evaluate(text)
    a = previous["programs"][name]
    require(all(measures[k] == a[k] for k in measures), ("Different R46c object", name))
    reloc = frame["objects"](obj.read_bytes())
    found = {}
    for key, symbol, body in frame["parse"](text):
        data = frame["analyze"](body, reloc.pop(symbol), a["by_path"][key])
        require(data["counts"] == diag["programs"][name]["paths"][key]["counts"], ("Different R46d refs", key))
        found[key] = dict(data["counts"])
    require(len(found) == 18 and not reloc, "Partial analysis")
    return {"object": p.digest(obj), "listing": qsha(code), "path_counts": found}


def qsha(code):
    return capture.q.sha(code)


def verification(root):
    start = read(root / "start.json")
    require(
        material() == start["design"] and p.digest(shutil.which("llvm-objdump")) == start["disassembler"],
        "Changed analysis or source",
    )
    diag = frame["measure"]()
    prior = json.loads(frame["checked"](frame["INPUT"] / "static.json", frame["STATIC"]))
    results = {}
    for parent in PARENTS:
        saved = {}
        for arm in ARMS:
            record = inspect(root, parent, arm)
            if arm != "meter":
                record["static"] = compare_object(root / parent / arm, INSPECT[parent][arm], prior, diag)
            saved[arm] = record
        results[parent] = saved
    return results
