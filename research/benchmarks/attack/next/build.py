"""R41. Build physically identical first-block experiments from the R39q commit."""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import replay as r31
from replay import fb, ledger, variant

SOURCE = "9508a84c37f7f6d518bffc552e02bc65a8e7d9af"
PLAN = ledger.ROOT / "docs/rd07/first-step-plan.md"
MODELS = ("base", "carry", "first", "both")
PATH = r31.WIRE
CONTACT = "numerics/contact.h"
CHECKS = ("check_sse2", "check_avx2")
FIELDS = ("total", "no_contact", "single", "seven", "stalls", "at_limit")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def text(name):
    return (HERE / name).read_text(encoding="utf8").rstrip()


def compare_header():
    code = variant.git("show", SOURCE + ":engine/" + CONTACT)
    require(code.count(b"namespace piano::physics {") == 1, "Contact namespace changed")
    return code.replace(b"namespace piano::physics", b"namespace piano::reference")


def edits(name):
    require(name in MODELS, "Unknown model")
    changes = []
    if name in ("carry", "both"):
        src = variant.git("show", SOURCE + ":engine/" + PATH).decode()

        def edit(old, new):
            changes.append(variant.Edit(PATH, old, new))

        edit("    float pendingAxial{};", "    float pendingAxial{}, predictedNext{};")
        edit(
            "    float strike(float velocity, float soft, float brightness) {",
            text("carry.inc") + "\n    float strike(float velocity, float soft, float brightness) {",
        )
        edit(
            "        ContactSum y;\n        const auto [contactBrightness",
            "        ContactSum y, initial;\n        const auto [contactBrightness",
        )
        end = "            y.accumulate(i, mul(q, g[i].shape), mul(g[i].hx, g[i].hProjection));\n        }"
        edit(
            end,
            end.removesuffix("        }") + "            predictPoint(initial, i, strings, false);\n        }\n"
            "        predictedNext = sum(initial);",
        )
        start = src.index("        ContactSum projection;", src.index("    float hammer() {"))
        stop = src.index(" - (bc * bx", start)
        edit(src[start:stop], "        float freeCompression = xh + dt * vh - predictedNext")
        edit("        ContactSum y;\n        V freeDecay", "        ContactSum y, ahead;\n        V freeDecay")
        end = "                y.accumulate(i, mul(projected, z.shape), mul(h, z.hProjection));"
        edit(end, end + "\n                predictPoint(ahead, i, S, uniform);")
        before = "            compression = xh - sum(y) - bShape * bx;"
        edit(before, before + "\n            predictedNext = sum(ahead);")
    if name in ("first", "both"):
        changes.append(variant.Edit(CONTACT, "        for (int it = 0; it < 7; ++it) {", text("first.inc")))
    return changes


def driver():
    files = [
        Path(__file__),
        PLAN,
        *(HERE / f for f in ("CMakeLists.txt", "solver.cpp", "first.inc", "carry.inc")),
    ]
    return {
        "r31": r31.driver(),
        "current": {p.relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in files},
    }


def programs(folder):
    result = {k: fb.exe(folder, k) for k in r31.KINDS}
    result.update({k: folder / "obj/Release" / (k + ".exe") for k in CHECKS})
    return result


def verify(folder, name):
    root = folder / name
    info = json.loads((root / "build.json").read_bytes())
    engine = root / "tree/engine"
    rev = info["source"]
    require(
        info["model"] == name
        and rev["commit"] == SOURCE
        and info["scripts"] == driver()
        and info["edits"] == list(map(asdict, edits(name)))
        and info["tree"] == variant.files(engine)
        and info["patch"] == ledger.digest(root / "patch.diff")
        and info["instrumented"] == ledger.digest(root / "first_strings.cpp")
        and (root / "first_strings.cpp").read_text(encoding="utf8")
        == r31.record_model((engine / PATH).read_text(encoding="utf8"))
        and (root / "baseline.h").read_bytes() == compare_header(),
        "Changed instrument " + name,
    )
    for k, exe in programs(root).items():
        require(info["binaries"][k]["sha256"] == ledger.digest(exe), "Binary changed " + k)
    return info


def build(folder, name, jobs):
    root = (folder / name).resolve()
    root.mkdir(parents=True)
    start = time.monotonic()
    scripts = driver()
    rev = variant.checkout(SOURCE, root / "tree")
    engine = root / "tree/engine"
    (root / "baseline.h").write_bytes(compare_header())
    patch = edits(name)
    (root / "patch.diff").write_text(variant.patch(engine, patch), encoding="utf8", newline="\n")
    measured = r31.record_model((engine / PATH).read_text(encoding="utf8"))
    (root / "first_strings.cpp").write_text(measured, encoding="utf8", newline="\n")
    commands = [
        ["cmake", "-S", str(HERE), "-B", "obj", "-A", "x64", "-DATELIER_MODEL_DIR=" + str(engine)],
        ["cmake", "--build", "obj", "--config", "Release", "--parallel", str(jobs)],
    ]
    with (root / "compiler.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
    binaries = {k: ledger.build_identity(exe) for k, exe in programs(root).items()}
    ledger.write_new(
        root / "build.json",
        {
            "model": name,
            "source": rev,
            "tree": variant.files(engine),
            "commands": commands,
            "scripts": scripts,
            "edits": list(map(asdict, patch)),
            "patch": ledger.digest(root / "patch.diff"),
            "binaries": binaries,
            "instrumented": ledger.digest(root / "first_strings.cpp"),
            "elapsed": time.monotonic() - start,
            "built": ledger.timestamp(),
        },
    )
    return name, verify(folder, name)["patch"]


def inputs(folder):
    info = {k: verify(folder, k) for k in MODELS}
    control = info["base"]
    for k, data in info.items():
        require(
            control["source"] == data["source"]
            and data["source"]["commit"] == SOURCE
            and control["binaries"]["full"]["observed_cmake"] == data["binaries"]["full"]["observed_cmake"],
            "Baseline and candidate differ",
        )
        expected = dict(control["tree"])
        changes = edits(k)
        for path in sorted({change.path for change in changes}):
            copy = (folder / "base/tree/engine" / path).read_text(encoding="utf8")
            for change in changes:
                if change.path == path:
                    copy = change.apply(copy)
            expected[path] = sha256(copy.encode()).hexdigest()
        require(expected == data["tree"], "Candidate source mismatch")
    return {
        k: {
            "patch": y["patch"],
            "proof": ledger.digest(folder / k / "build.json"),
            "binaries": {n: b["sha256"] for n, b in y["binaries"].items()},
        }
        for k, y in info.items()
    }


def solve(path):
    output = subprocess.check_output([path])
    data = dict(zip(FIELDS, map(int, output.split()), strict=True))
    require(data["total"] == 1000000 and min(data.values()) > 0, "Contact test has missing cases")
    return data


def proof(folder):
    start = ledger.timestamp()
    versions = inputs(folder)
    comparison = {}
    for k in MODELS:
        programs_here = programs(folder / k)
        checks = {target: solve(programs_here[target]) for target in CHECKS}
        require(checks[CHECKS[0]] == checks[CHECKS[1]], "Widths changed contact outcomes")
        if k == "base":
            control = checks
            continue
        require(control == checks, "Candidate solver counts differ")
        trees = {"base": folder / "base", "candidate": folder / k}
        with tempfile.TemporaryDirectory(dir=folder) as path:
            items = fb.proof(trees, Path(path))
            edges = fb.edges(trees, Path(path), False)
        require(len(items) == 54 and len(edges) == 36, "Incomplete checks")
        comparison[k] = {"solver": checks, "standard": items, "edge": edges}
    require(versions == inputs(folder), "Changed during validation")
    ledger.write_new(
        folder / "proof.json",
        {
            "id": "R41",
            "revision": SOURCE,
            "inputs": versions,
            "scripts": driver(),
            "started": start,
            "ended": ledger.timestamp(),
            "host": ledger.environment(),
            "base": control,
            "tests": comparison,
        },
    )


def signals(folder):
    data = json.loads((folder / "proof.json").read_bytes())
    require(
        data["inputs"] == inputs(folder)
        and data["revision"] == SOURCE
        and data["scripts"] == driver()
        and set(data["tests"]) == set(MODELS[1:]),
        "Changed proof",
    )
    audio = {}
    for records in data["tests"].values():
        require(
            len(records["standard"]) == 54 and len(records["edge"]) == 36 and records["solver"] == data["base"],
            "Incomplete proof",
        )
        for row in records["standard"]:
            if row["kind"] == "full":
                require(audio.setdefault(tuple(row["case"]), row["sha256"]) == row["sha256"], "Changed output")
    require(set(audio) == set(fb.cases()), "Unmeasured case")
    return audio


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("build", "proof", "verify"))
    p.add_argument("root", type=Path)
    p.add_argument("--parallel", type=int, default=2, choices=range(1, 5))
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    args = p.parse_args()
    if args.action == "build":
        with ThreadPoolExecutor(args.parallel) as workers:
            for record in workers.map(lambda k: build(args.root, k, args.jobs), MODELS):
                print(record, flush=True)
        inputs(args.root)
    else:
        if args.action == "proof":
            proof(args.root)
        print(len(signals(args.root)))
