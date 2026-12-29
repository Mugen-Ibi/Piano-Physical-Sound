"""R46c. Compare 256-bit register allocation and use the unmodified R46b signal oracle."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import static_sites as sites

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "contract"))
import models

v, p, require = models.variant, models.ledger, sites.require
FIX = HERE.parent / "cost46"
ABI = p.ROOT / "research/measurements/rd07/first-step-abi-win.json"
ABI_TAG = "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c"
OBJECTS = ("base", "vl", "local", "localvl")
PROGRAMS = ("same_source", "same_parent")
SOURCES = {"parent": "base", "prediction": "local"}


def scripts():
    paths = [
        Path(__file__),
        HERE / "gate.h",
        HERE / "CMakeLists.txt",
        HERE / "plan.md",
        HERE / "test_sites.py",
        Path(sites.__file__),
        FIX / "probe.cpp",
        FIX / "trace.h",
        FIX / "count.h",
    ]
    return {x.relative_to(p.ROOT).as_posix(): p.digest(x) for x in paths} | models.scripts()


def reference():
    require(p.digest(ABI) == ABI_TAG, "R41d reference changed")
    old = json.loads(ABI.read_bytes())
    info = old["start"]["inputs"]["models"]
    require(
        old["source"] == models.BASE and not old["holds"]["local"] and info["scripts"] == models.scripts(),
        "R41d identity",
    )
    return info


def probe():
    prior = (FIX / "probe.cpp").read_text(encoding="utf8")
    text = v.Edit(
        "probe.cpp", "int main() {", '#include "gate.h"\nint main() {\n    if (!canCompare()) return 77;'
    ).apply(prior)
    return text.encode()


def materialize(root):
    info = reference()
    manifest = {}
    for slot, name in SOURCES.items():
        checkout = v.checkout(models.BASE, root / slot)
        engine = root / slot / "engine"
        patch = v.patch(engine, models.changes(name))
        target = root / slot / "diff.patch"
        target.write_bytes(patch.encode())
        require(p.digest(target) == info["models"][name]["patch"], "R41d patch identity")
        manifest[slot] = {"source": checkout, "patch": p.digest(target), "files": v.files(engine)}
    (root / "observer.cpp").write_bytes(probe())
    return manifest


def obj(root, name):
    matches = list((root / (name + ".dir") / "Release").glob("*.obj"))
    require(len(matches) == 1, f"unexpected object list {matches}")
    return matches[0]


def exe(root, name):
    return root / "Release" / (name + ".exe")


def disassemble(tool, path):
    return subprocess.check_output([tool, "-d", "--no-show-raw-insn", path.name], cwd=path.parent)


def compiler(root, name):
    proj = root / (name + ".vcxproj")
    content = proj.read_text(encoding="utf-8-sig")
    # Require an explicit setting on every generated Release build.
    chunks = re.findall(r"<ItemDefinitionGroup\b(.*?)</ItemDefinitionGroup>", content, re.DOTALL)
    entries = [s for s in chunks if re.search(r"==.Release\|x64", s)]
    require(len(entries) == 1, ("Release settings", name))
    text = entries[0]
    extended = name in ("vl", "localvl")
    if extended:
        require(
            ("/vlen=256" in text or "<EnableVectorLength>VectorLength256</EnableVectorLength>" in text)
            and ("AdvancedVectorExtensions512" in text or "/arch:AVX512" in text),
            "missing 256-bit override or ISA",
        )
    else:
        require(
            "/vlen" not in text
            and "<EnableVectorLength>" not in text
            and ("AdvancedVectorExtensions2" in text or "/arch:AVX2" in text),
            "parent options changed",
        )
    # CMake may map flags to typed project properties. Inspect the actual CL
    # command too and reject a missing /vlen or a second, contradictory flag.
    log = root / f"{name}.dir/Release/{name}.tlog/CL.command.1.tlog"
    lines = log.read_text(encoding="utf-16").splitlines()
    verify_flags(lines, extended)
    return {"vcxproj": p.digest(proj), "compiler_log": p.digest(log)}


def verify_flags(lines, extended):
    cmds = [line.split() for line in lines if line.strip() and not line.startswith("^")]
    require(len(cmds) == 1, "expected one source per comparison")
    options = [s.lower() for s in cmds[0]]
    target = (["/arch:avx512", "/vlen=256"] if extended else ["/arch:avx2"]) + ["/fp:precise"]
    flags = [s for s in options if s.startswith(("/arch:", "/vlen", "/fp:"))]
    require(sorted(flags) == sorted(target) and "/o2" in options, "unexpected CL command")


def build(root):
    root.mkdir(parents=True)
    tool = Path(shutil.which("llvm-objdump")).resolve(strict=True)
    commands = [
        ["cmake", "-S", str(HERE), "-B", ".", "-A", "x64"],
        ["cmake", "--build", ".", "--config", "Release", "--parallel", "3"],
    ]
    start = {
        "schema": 1,
        "system": p.environment(),
        "time": p.timestamp(),
        "fixtures": scripts(),
        "reference": ABI_TAG,
        "observer": materialize(root),
        "tool": p.digest(tool),
        "version": subprocess.check_output([tool, "--version"], text=True).splitlines()[0],
        "commands": commands,
    }
    p.write_new(root / "start.json", start)
    with (root / "build.log").open("xb") as stream:
        for cmd in commands:
            subprocess.run(cmd, cwd=root, stdout=stream, stderr=subprocess.STDOUT, check=True)
    require(
        not re.search(rb"\b(?:D9002|D9025|D9024)\b", (root / "build.log").read_bytes()), "arch flag diagnostic"
    )
    for name in OBJECTS:
        out = root / (name + ".asm")
        with out.open("xb") as stream:
            stream.write(disassemble(tool, obj(root, name)))
    p.write_new(root / "static.json", analyze(root))


def analyze(root):
    start = json.loads((root / "start.json").read_bytes())
    info = reference()
    require(
        start["fixtures"] == scripts() and (root / "observer.cpp").read_bytes() == probe(), "sources changed"
    )
    tool = shutil.which("llvm-objdump")
    require(tool and p.digest(tool) == start["tool"], "disassembler changed")
    for slot, name in SOURCES.items():
        stored = start["observer"][slot]
        require(
            v.files(root / slot / "engine") == stored["files"]
            and stored["source"]["commit"] == models.BASE
            and p.digest(root / slot / "diff.patch") == stored["patch"] == info["models"][name]["patch"],
            "input changed",
        )
    results = {}
    for name in OBJECTS:
        path = obj(root, name)
        listing = root / (name + ".asm")
        require(disassemble(tool, path) == listing.read_bytes(), "disassembly differs")
        detail = sites.evaluate(listing.read_text(encoding="utf8"))
        results[name] = dict(
            object=p.digest(path),
            size=path.stat().st_size,
            project=compiler(root, name),
            listing=p.digest(listing),
            **detail,
        )
    effects = {
        tag: sites.judge(results[tag], results[other]) for tag, other in [("base", "vl"), ("local", "localvl")]
    }
    linked = {name: p.build_identity(exe(root, name)) for name in PROGRAMS}
    return {
        "schema": 1,
        "inputs": p.digest(root / "start.json"),
        "log": p.digest(root / "build.log"),
        "binaries": linked,
        "programs": results,
        "comparisons": effects,
    }


def oracle(text):
    rows = text.splitlines()
    require(
        len(rows) == 6
        and re.fullmatch(r"CPUID1.ECX=[a-f0-9]{8} CPUID7.EBX=[a-f0-9]{8} XCR0=[a-f0-9]+", rows[0])
        and rows[1] == "repeat checked=552970560",
        "bad register probe or missing repeat",
    )
    require(
        rows[2:] == [f"edges rate={rate} checked=1143048" for rate in (96000, 88200, 48000, 44100)],
        "edge counts",
    )
    return rows


def observe(root, rerun=False):
    results = analyze(root)
    require(results == json.loads((root / "static.json").read_bytes()), "object identities changed")
    checks = {}
    for name in PROGRAMS:
        path = root / (name + ".txt")
        if not rerun:
            with path.open("xb") as out:
                subprocess.run(
                    [str(exe(root, name))], cwd=root, stdout=out, stderr=subprocess.STDOUT, check=True
                )
        checks[name] = oracle(path.read_text(encoding="ascii"))
    require(checks[PROGRAMS[0]] == checks[PROGRAMS[1]], "inconsistent host or oracle")
    stamp = {k: v for k, v in json.loads((root / "start.json").read_bytes()).items() if k != "observer"}
    return dict(
        **results,
        build=stamp,
        reference=models.BASE,
        signals=checks,
        advance={
            name: result["register_hypothesis"] and not result["hold_width_or_fusion"]
            for name, result in results["comparisons"].items()
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("build", "measure", "verify"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    root = args.folder.resolve()
    start = time.monotonic()
    if args.action == "build":
        build(root)
        print("build", p.digest(root / "static.json"))
        return
    proof = observe(root, args.action == "verify")
    report = root / "summary.json"
    if args.action == "measure":
        p.write_new(report, proof)
        p.write_new(root / "finish.json", {"summary": p.digest(report), "seconds": time.monotonic() - start})
    require(
        proof == json.loads(report.read_bytes())
        and json.loads((root / "finish.json").read_bytes())["summary"] == p.digest(report),
        "witness changed",
    )
    for name, r in proof["programs"].items():
        print(name, r["uniform"])
    print(proof["advance"], p.digest(report))


if __name__ == "__main__":
    main()
