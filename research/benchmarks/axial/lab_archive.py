"""Stage verified historical labs. Only --stage leaves files behind."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
PIN = "00582a0"


def read(path):
    return json.loads(path.read_bytes())


def check(ok, item):
    if not ok:
        raise ValueError(f"Archive mismatch: {item}")


def verify(path, expected):
    check(sha256(path.read_bytes()).hexdigest() == expected, path)


def checkout_path(name):
    """Resolve archive keys without changing paths in the reconstructed tree."""
    if name.startswith(("benchmarks/", "measurements/", "tools/")):
        return ROOT / "research" / name
    return ROOT / name


def dependencies(index, root):
    for name, expected in index["dependencies"].items():
        path = checkout_path(name)
        content = path.read_bytes() if path.is_file() else b""
        if sha256(content).hexdigest() != expected and root != ROOT:
            content = subprocess.check_output(["git", "show", f"{PIN}:{name}"], cwd=ROOT)
        check(sha256(content).hexdigest() == expected, f"{name} (requires {PIN})")
        if root != ROOT:
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)


def sources(module, evidence):
    """Run the original generators until their first CMake command, without compiling."""
    class Generated(Exception):
        pass

    def until_cmake(cmd, **kwargs):
        if cmd[0] == "cmake":
            raise Generated
        check(cmd[0] == sys.executable and cmd[2].name == "axial_shift.py", cmd)
        return subprocess.run(cmd, **kwargs)

    def checkout(ref, target):
        check(commit.startswith(ref), ref)
        raw = subprocess.check_output(["git", "archive", "--format=tar", commit, "--", "engine"], cwd=ROOT)
        check(sha256(raw).hexdigest() == manifest["revision"]["archive_sha256"], commit)
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            archive.extractall(target, filter="data")

    for label in module.labels:
        manifest = read(evidence / label / "manifest.json")
        commit = manifest["revision"]["commit"]
        driver = SimpleNamespace(run=until_cmake, STDOUT=subprocess.STDOUT)
        with patch.object(module.variant, "checkout", checkout), patch.object(module, "sp", driver):
            try:
                module.build(label)
            except Generated:
                pass
        folder = module.HERE / label
        check(module.variant.files(folder / "tree/engine") == manifest["engine"], label)
        for name, expected in manifest["sources"].items():
            # R34's original used port31. Its portable generator has a separate ZIP hash.
            path = folder / name
            if not path.exists():
                path = (evidence if name == "build.py" else module.HERE) / name
            verify(path, expected)
        print(label, "engine and generated sources match")


def main(experiment, number, audit):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--stage", action="store_true", help="create a fresh build input directory")
    action.add_argument("--sources", action="store_true", help="also regenerate source using Git history")
    args = parser.parse_args()
    data = ROOT / "research/measurements/rd07" / experiment
    code = ROOT / "research/benchmarks" / experiment / "snapshot"
    index = read(data / "archive.json")
    for name, digest in index["files"].items():
        verify(checkout_path(name), digest)
    with tempfile.TemporaryDirectory() as temp:
        root = ROOT if args.stage else Path(temp)
        dependencies(index, root)
        work = root / "artifacts/rd07"
        work.mkdir(parents=True, exist_ok=True)
        lab = Path(tempfile.mkdtemp(prefix=number + "-", dir=work)) if args.stage else work / number
        for name in index["files"]:
            path = checkout_path(name)
            if path.is_relative_to(code):
                target = lab / path.relative_to(code)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
        snapshot = data / "snapshot"
        if experiment == "axial":
            evidence = snapshot / "evidence"
            (lab / "evidence/base").mkdir(parents=True)
            shutil.copyfile(evidence / "base/manifest.json", lab / "evidence/base/manifest.json")
        else:
            evidence = snapshot
            shutil.copyfile(snapshot / "PLAN.md", lab / "PLAN.md")
            capacity = "benchmarks/capacity/capacity.cpp"
            shutil.copyfile(checkout_path(capacity) if args.stage else root / capacity, lab / "bench/capacity.cpp")
        if args.stage:
            print(lab)
            return
        sys.path.insert(0, str(lab))
        proof = read(evidence / "proof.json")
        verify(evidence / "attacks.json", proof["attacks"])
        for name, expected in proof["inputs"].items():
            if name == "fb":
                verify(root / "tools/first_block.py", expected)
            elif name == "proof.py":
                verify(lab / name, expected)
            else:
                verify(evidence / name / "manifest.json", expected)
        if args.sources:
            import importlib
            sources(importlib.import_module("build" if experiment == "axial" else "source"), evidence)
        audit(root, lab, snapshot, index)
