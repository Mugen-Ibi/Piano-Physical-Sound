"""Run from the repository root. Only write under a new free-state38 subdirectory."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RD = ROOT / "artifacts/rd07"
MODELS = {
    label: RD / ("r38e/full1" if label.startswith("D") else "free38/full2")
    / "engines" / label / "source/engine"
    for label in ("D1", "D3", "L1", "V1", "V3")
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sources():
    paths = [HERE / name for name in ("probe.h", "probe.cpp", "compare.cpp", "run.py")]
    for directory in MODELS.values():
        paths += [directory / "physics/strings.cpp", *sorted(directory.rglob("*.h"))]
    return {path.relative_to(ROOT).as_posix(): sha(path) for path in paths}


def run(name):
    parent = RD / "free-state38"
    out = (parent / name).resolve()
    if out.parent != parent or out.exists():
        raise ValueError("Choose a new run name")
    out.mkdir(parents=True)
    vc = Path("C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/VC/Tools/MSVC/14.52.37025")
    kit = Path("C:/Program Files (x86)/Windows Kits/10")
    version = "10.0.26100.0"
    cl = vc / "bin/Hostx64/x64/cl.exe"
    os.environ.update(TEMP=str(out), TMP=str(out), TMPDIR=str(out))
    os.environ.pop("CL", None)
    os.environ.pop("_CL_", None)
    os.environ["PATH"] = str(cl.parent) + ";" + os.environ["PATH"]
    os.environ["INCLUDE"] = ";".join(map(str, [vc / "include"] + [
        kit / "Include" / version / i for i in ("ucrt", "um", "shared", "winrt")]))
    os.environ["LIB"] = ";".join(map(str, [vc / "lib/x64", kit / "Lib" / version / "ucrt/x64",
                                         kit / "Lib" / version / "um/x64"]))
    identity = sources()
    (out / "sources.json").write_text(json.dumps(identity, indent=2))
    opts = [cl, "/utf-8", "/std:c++20", "/EHsc", "/MT", "/DNDEBUG", "/O2", "/Ob2",
            "/fp:precise", "/permissive-", "/W4"]
    errors = 0
    report = {}
    for width in ("sse2", "avx2"):
        directory = out / width
        directory.mkdir()
        extra = ["/DATELIER_WIDE", "/arch:AVX2"] if width == "avx2" else []
        with (directory / "build.log").open("wb") as log:
            def build(args):
                cmd = [*opts, *extra, *args]
                log.write((subprocess.list2cmdline(cmd) + "\n").encode("utf8"))
                log.flush()
                subprocess.run(cmd, cwd=directory, stdout=log, stderr=subprocess.STDOUT, check=True)
            for label, src in MODELS.items():
                rename = [f"/D{ns}={ns}_{label}" for ns in ("piano", "atelier", "coupled")]
                if label.startswith("V"):
                    rename.append("/DVECTOR_TAIL")
                build(["/c", "/I" + str(src), "/I" + str(src / "include"), *rename,
                       "/DENGINE=" + label, "/Fo" + label + ".obj", HERE / "probe.cpp"])
            build([HERE / "compare.cpp", *(x + ".obj" for x in MODELS), "/Fe:compare.exe",
                   "/link", "/CGTHREADS:1"])
        exe = directory / "compare.exe"
        print(width, "built", flush=True)
        with (directory / "results.csv").open("wb") as data, (directory / "diagnostic.log").open("wb") as log:
            result = subprocess.run([exe], cwd=directory, stdout=data, stderr=log)
        if result.returncode not in (0, 1):
            result.check_returncode()
        with (directory / "results.csv").open() as data:
            rows = list(csv.DictReader(data))
        if len(rows) != 264 or {(r["candidate"], int(r["midi"])) for r in rows} != {
                (tag, k) for tag in ("L1", "V1", "V3") for k in range(21, 109)}:
            raise RuntimeError("Incomplete results")
        totals = {}
        for label in ("L1", "V1", "V3"):
            group = [r for r in rows if r["candidate"] == label]
            totals[label] = {key: sum(int(r[key]) for r in group) for key in
                             ("samples", "split_blocks", "single_states", "active_packed", "damped",
                              "physical_mismatches", "synthetic_mismatches", "coverage_errors")}
        report[width] = dict(totals=totals, exe=sha(exe), csv=sha(directory / "results.csv"),
                             log=sha(directory / "diagnostic.log"), exit=result.returncode)
        errors += result.returncode + sum(group[k] for group in totals.values() for k in
                                          ("physical_mismatches", "synthetic_mismatches", "coverage_errors"))
        print(width, totals, flush=True)
    if sources() != identity:
        raise RuntimeError("Input changed")
    (out / "summary.json").write_text(json.dumps(report, indent=2))
    return int(errors != 0)


if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
