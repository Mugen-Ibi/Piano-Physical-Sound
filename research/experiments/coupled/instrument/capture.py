"""R38c. Reproducible separate observation builds on the R38a grid."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from . import variants as v
from .. import trial
from research.framework import provenance as ledger, variant

HERE = Path(__file__).resolve().parent
WIDTHS = ("sse2", "avx2")


def grid():
    rows = []
    for rate in trial.RATES:
        group = [g[1:] for g in trial.grid() if g[0] == rate]
        rows.append(str(len(group)))
        rows.extend(" ".join(map(str, item)) for item in group)
    return ("\n".join(rows) + "\n").encode("ascii")


def inputs():
    return {p.name: ledger.digest(p) for p in [v.PLAN, HERE / "CMakeLists.txt", HERE / "capture.py",
                                              HERE / "probe.cpp", HERE / "variants.py"]}


def run(folder, target, name, jobs):
    v.verify(folder, name)
    src = (folder / name).resolve()
    root = (target / name).resolve()
    root.mkdir(parents=True)
    engine = src / "source/engine"
    identity = variant.identity(src)
    identity.pop("changes")  # The patch is linked to the source copy by hash.
    code = inputs()
    args = ["cmake", "-S", str(HERE), "-B", "build", "-DCMAKE_BUILD_TYPE=Release", "-DREF=" + str(engine)]
    exe = root / "build"
    suffix = ""
    if os.name == "nt":
        args.extend(["-A", "x64"])
        exe /= "Release"
        suffix = ".exe"
    commands = [args, ["cmake", "--build", "build", "--config", "Release", "--parallel", str(jobs)]]
    start = time.monotonic()
    t = ledger.timestamp()
    stimulus = grid()
    (root / "grid.txt").write_bytes(stimulus)
    data = {}
    with (root / "compiler.log").open("xb") as log:
        for cmd in commands:
            subprocess.run(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
        for width in WIDTHS:
            path = exe / ("probe_" + width + suffix)
            binary = ledger.build_identity(path)
            files = [root / f"{width}.{ext}" for ext in ("csv", "f64")]
            if any(p.exists() for p in files):
                raise ValueError("Used output path")
            subprocess.run([path, *files], input=stimulus, cwd=root, check=True, stdout=log, stderr=log)
            if ledger.digest(path) != binary["sha256"] or inputs() != code:
                raise ValueError("Probe changed")
            data[width] = dict(binary=binary, sha256={f.name: ledger.digest(f) for f in files})
    v.verify(folder, name)
    ledger.write_new(root / "native.json", dict(id="R38c", instrument=identity, name=name, started=t,
                                              elapsed=time.monotonic()-start, data=data, commands=commands,
                                              grid=ledger.digest(root / "grid.txt"), code=code,
                                              environment=ledger.environment()))


def verify(folder, target, name):
    v.verify(folder, name)
    src = (folder / name).resolve()
    model = variant.identity(src)
    model.pop("changes")
    out = target / name
    record = json.loads((out / "native.json").read_bytes())
    if (record["id"] != "R38c" or record["name"] != name or record["instrument"] != model
            or record["code"] != inputs() or (out / "grid.txt").read_bytes() != grid()
            or ledger.digest(out / "grid.txt") != record["grid"]):
        raise ValueError("Different input")
    for w in WIDTHS:
        observed = {p.name: ledger.digest(p) for p in [out / f"{w}.csv", out / f"{w}.f64"]}
        if record["data"][w]["sha256"] != observed:
            raise ValueError("Different native results")
    return record


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("--names", nargs="+", choices=v.MODELS[1:], default=v.MODELS[1:])
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    for label in a.names:
        run(a.folder, a.target, label, a.jobs)
        print(label, verify(a.folder, a.target, label)["elapsed"], flush=True)
