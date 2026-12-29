"""Observe transverse string states at the R45a strikes, separately from acoustic output."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

import numpy as np

from research.framework import provenance as p
from research.framework import variant

from ..mechanism45 import analyze
from ..mechanism45 import build as original

HERE = Path(__file__).resolve().parent
REFERENCE = p.ROOT / "research/measurements/rd07/mechanism-rebuild.json"
CASES = ("control", "curve")
VELOCITIES = (12, 111)
KEYS = range(21, 69)
MS = (25, 200, 400, 600)
CONTACT = 1200
require = analyze.require


def inputs():
    files = [HERE / x for x in ("plan.md", "witness.cpp", "CMakeLists.txt", "acquire.py")]
    files += [REFERENCE, Path(analyze.__file__), Path(p.__file__)]
    return original.inputs() | {f.relative_to(p.ROOT).as_posix(): p.digest(f) for f in files}


def ref(tag, name):
    folder = original.directory(tag) / name
    manifest = json.loads((folder / "manifest.json").read_bytes())
    traces = analyze.read(folder)
    ledger = json.loads(REFERENCE.read_bytes())
    require(
        ledger["paired_rebuild"] and name in CASES and manifest["files"]["trace.bin"] == ledger["hashes"][name],
        "not the R45a trace",
    )
    return manifest, traces


def capture(root, name, tag):
    sample, _ = ref(tag, name)
    folder = root / name
    source = folder / "source"
    engine = source / "engine"
    git = variant.checkout(original.SOURCE, source)
    diff = variant.patch(engine, original.models.edits(name))
    (folder / "change.patch").write_text(diff, encoding="utf8", newline="\n")
    (folder / "force.cpp").write_text(original.force_tap(engine), encoding="utf8", newline="\n")
    require(git == sample["git"] and variant.files(engine) == sample["engine"], "engine differs")
    for f in ("change.patch", "force.cpp"):
        require(p.digest(folder / f) == sample["files"][f], f"mismatching input {f}")
    commands = [
        ["cmake", "-S", str(HERE), "-B", ".", "-A", "x64"],
        ["cmake", "--build", ".", "--config", "Release", "--target", "witness", "-j", "2"],
        [str(folder / "Release/witness.exe")],
    ]
    p.write_new(folder / "commands.json", commands)
    with (folder / "build.log").open("xb") as log:
        for cmd in commands:
            subprocess.run(cmd, cwd=folder, check=True, stdout=log, stderr=subprocess.STDOUT)


def check(root, name, tag):
    sample, traces = ref(tag, name)
    folder = root / name
    require(variant.files(folder / "source/engine") == sample["engine"], "source differs")
    for f in ("change.patch", "force.cpp"):
        require(p.digest(folder / f) == sample["files"][f], "input changed")
    snapshot = {
        f: p.digest(folder / f)
        for f in ("commands.json", "build.log", "states.f32", "force.cpp", "change.patch")
    }
    receipt = {
        "files": snapshot,
        "executable": p.build_identity(folder / "Release/witness.exe"),
        "prior": sample["files"]["trace.bin"],
        "tree": sample["git"]["engine_tree"],
    }
    return receipt, traces


def inspect(root):
    start = json.loads((root / "start.json").read_bytes())
    require(
        start["schema"] == 1 and start["scripts"] == inputs() and start["revision"] == original.SOURCE,
        "frozen inputs changed",
    )
    materials = {}
    traces = {}
    for name in CASES:
        materials[name], traces[name] = check(root, name, start["reference"])
    proof = {"schema": 1, "start": p.digest(root / "start.json"), "observations": materials}
    return proof, traces


def verified(root):
    proof, traces = inspect(root)
    require(json.loads((root / "proof.json").read_bytes()) == proof, "changed observations")
    require(
        json.loads((root / "finish.json").read_bytes())["proof"] == p.digest(root / "proof.json"),
        "changed proof",
    )
    return traces


def data(filename, traces):
    raw = np.fromfile(filename, dtype="<f4")
    require(filename.stat().st_size == 4 * raw.size and np.isfinite(raw).all(), "invalid trace")
    pos = 0

    def take(*shape):
        nonlocal pos
        end = pos + int(np.prod(shape))
        require(end <= len(raw), "truncated trace")
        block = raw[pos:end].reshape(shape)
        pos = end
        return block

    for k in KEYS:
        for j, v in enumerate(VELOCITIES):
            note = traces[k - 21, j]
            expected = note["trace"][:, -1]
            header = take(5)
            wires = 1 if k < 29 else 2 if k < 41 else 3
            n = int(header[4])
            require(
                2 <= n <= 96 and np.array_equal(header, [k, v, note["speed"], wires, n]), "header/launch speed"
            )
            table = take(n, 15)
            force = take(CONTACT)
            require(
                force.tobytes() == expected[:CONTACT].tobytes()
                and np.all(expected[CONTACT:] == 0)
                and force.min() >= 0
                and force.max() > 0,
                "force",
            )
            state = take(len(MS), n, 4, 2)
            require(
                np.all(np.diff(table[:, 0]) > 0) and 0 < table[0, 0] < table[-1, 0] <= 16000, "partial order"
            )
            require(
                np.all(table[:, 7 + 2 * wires : 13] == 0) and np.all(state[:, :, wires:3] == 0), "unused wires"
            )
            yield (k, v), wires, table, force, state
    require(pos == len(raw), "unexpected trailing data")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--reference", help="R45a run name, e.g. checked")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    begin = time.monotonic()
    if args.reference:
        root.mkdir(parents=True)
        p.write_new(
            root / "start.json",
            {
                "schema": 1,
                "scripts": inputs(),
                "reference": args.reference,
                "revision": original.SOURCE,
                "system": p.environment(),
                "started": p.timestamp(),
            },
        )
        for name in CASES:
            capture(root, name, args.reference)
        proof, _ = inspect(root)
        p.write_new(root / "proof.json", proof)
    else:
        proof, _ = inspect(root)
        require(proof == json.loads((root / "proof.json").read_bytes()), "changed receipt")
    _, traces = inspect(root)
    for name in CASES:
        count = sum(1 for _ in data(root / name / "states.f32", traces[name]))
        print(name, count, "identical force histories")
    if args.reference:
        p.write_new(
            root / "finish.json", {"seconds": time.monotonic() - begin, "proof": p.digest(root / "proof.json")}
        )
    verified(root)


if __name__ == "__main__":
    main()
