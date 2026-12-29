"""Run a revision's complete native test suite against a recorded engine variant.

Use a fresh build tree. No overlay on the current checkout, instrument directory
or archived tests. Keep the return code, JUnit and the compiler's own output.
"""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import time
import xml.etree.ElementTree as et
from hashlib import sha256

from . import provenance as ledger, variant

INPUTS = ("CMakeLists.txt", "applications", "examples", "tests")


def regression_inputs(commit):
    # The score reader moved into tests. Select files from the model's
    # revision, never from the working tree running the comparison.
    legacy = "tools/moonlight_audit.py"
    if variant.git("ls-tree", "--name-only", commit, "--", legacy):
        return (*INPUTS, legacy)
    return INPUTS


def stage(model, folder):
    model = model.resolve()
    identity = variant.identity(model)
    identity.pop("changes")
    source = identity["source"]["commit"]
    inputs = regression_inputs(source)
    archive = variant.git("archive", "--format=tar", source, "--", *inputs)
    folder.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
        for m in tf:
            if m.isdir():
                continue
            path = folder/m.name
            if (not m.isfile() or not path.resolve().is_relative_to(folder.resolve())
                    or not any(Path(m.name).is_relative_to(n) for n in inputs)):
                raise ValueError(m.name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as fp:
                shutil.copyfileobj(tf.extractfile(m), fp)
    shutil.copytree(model/"source/engine", folder/"engine")
    if variant.files(folder/"engine") != variant.files(model/"source/engine"):
        raise ValueError("Instrument copy changed")
    variant.verify(model)
    return dict(variant=identity, archived=sha256(archive).hexdigest())


def parse(path):
    tree = et.parse(path)
    rows = tree.findall(".//testcase")
    if not rows or len(rows) != len({c.attrib["name"] for c in rows}):
        raise ValueError("Missing or duplicate cases")
    return {c.attrib["name"]: ("failed" if c.find("failure") is not None or c.find("error") is not None
                               else "skipped" if c.find("skipped") is not None else c.attrib.get("status", "unknown"))
            for c in rows}


def run(model, folder, jobs):
    begin = time.monotonic()
    info = stage(model, folder)
    build = ["cmake", "-S", ".", "-B", "build", "-DATELIER_BUILD_BENCHMARKS=OFF",
             "-DATELIER_BUILD_SHARED=ON", "-DBUILD_TESTING=ON", "-DCMAKE_BUILD_TYPE=Release"]
    if os.name == "nt":
        build += ["-A", "x64", "-DPython3_EXECUTABLE=" + sys.executable]
    commands = [build, ["cmake", "--build", "build", "--config", "Release", "--parallel", str(jobs)],
                ["ctest", "--test-dir", "build", "-C", "Release", "--output-on-failure", "--no-tests=error",
                 "--output-junit", str((folder/"tests.xml").resolve()), "-j", str(jobs)]]
    info.update(commands=commands, timestamp=ledger.timestamp(), code=ledger.digest(__file__),
                environment=ledger.environment(), inputs=variant.files(folder))
    ledger.write_new(folder/"start.json", info)
    with (folder/"check.log").open("xb") as log:
        for cmd in commands[:2]:
            subprocess.run(cmd, cwd=folder, check=True, stdout=log, stderr=subprocess.STDOUT)
        proc = subprocess.run(commands[-1], cwd=folder, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                              stdout=log, stderr=subprocess.STDOUT)
    status = parse(folder/"tests.xml")
    if any(ledger.digest(folder/k) != v for k, v in info["inputs"].items()):
        raise ValueError("Source changed during test")
    variant.verify(model)
    result = dict(identity=info["variant"], archived=info["archived"], returncode=proc.returncode,
                  files={p: ledger.digest(folder/p) for p in ["start.json", "tests.xml", "check.log"]},
                  seconds=time.monotonic()-begin, tests=status)
    ledger.write_new(folder/"result.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--jobs", type=int, choices=range(1, 17), default=2)
    a = parser.parse_args()
    failures = 0
    for name in a.models:
        if not name or name in (".", "..") or Path(name).name != name:
            raise ValueError("Invalid model name")
        result = run(a.folder/name, a.target/name, a.jobs)
        print(name, result["returncode"], len(result["tests"]), result["seconds"],
              {k: v for k, v in result["tests"].items() if v != "run"}, flush=True)
        failures += result["returncode"] != 0
    sys.exit(1 if failures else 0)
