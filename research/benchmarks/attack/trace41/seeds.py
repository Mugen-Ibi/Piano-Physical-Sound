"""R41k seed experiment. Reuse only the unmodified k1 build helper functions."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import subprocess

from . import collect as c

WIDTHS = ("sse2", "avx2")
require = c.require
sha = c.sha


def edits():
    top = "#include <cmath>"
    entry = "        fullCompliance = compliance;"
    return c.changes() + [
        c.variant.Edit("physics/strings.cpp", top, top + "\n#include <cstdio>\n#include <cstdlib>"),
        c.variant.Edit("physics/strings.cpp", entry, entry + "\n" + c.source(c.HERE / "seed.inc")),
    ]


def driver():
    files = c.driver()
    files["contract.cpp"] = c.replace(files["contract.cpp"],
        '        require(std::fwrite(rows, sizeof(rows[0]), n, output) == n, "trace write");',
        '''        for (unsigned i = 0; i < n; ++i)
            require(std::fwrite(rows[i][32], sizeof(rows[i][32]), 1, output) == 1, "trace write");''')
    return files


def sources():
    return dict(base=c.sources(), seed={n: sha(c.HERE / n) for n in ("seed-plan.md", "seeds.py", "seed.inc")})


def build(folder):
    folder.mkdir(parents=True)
    tmp = folder / "tmp"
    tmp.mkdir()
    for k in ("TMPDIR", "TMP", "TEMP"):
        os.environ[k] = str(tmp)
    origin = c.variant.checkout(c.REV, folder / "source")
    patch = c.variant.patch(folder / "source/engine", edits())
    (folder / "model.patch").write_bytes(patch.encode())
    (folder / "driver").mkdir()
    for n, data in driver().items():
        (folder / "driver" / n).write_bytes(data.encode())
    jobs = []
    for src, dst, name, flag in (
        ("source/engine", "build", "atelier_engine", "-DATELIER_BUILD_SHARED=ON"),
        ("driver", "host", "host_probe", "-DATELIER_INCLUDE=" + str(folder / "source/engine/include")),
    ):
        jobs += [
            ["cmake", "-S", src, "-B", dst, "-DCMAKE_BUILD_TYPE=Release", flag] +
            (["-A", "x64"] if c.OS == "win" else []),
            ["cmake", "--build", dst, "--config", "Release", "--target", name, "-j", "1"],
        ]
    c.write(folder / "start.json", dict(inputs=sources(), origin=origin, jobs=jobs, env=c.ledger.environment(),
            patch=sha(folder / "model.patch"), engine=c.variant.files(folder / "source/engine")))
    with (folder / "build.log").open("xb") as f:
        for cmd in jobs:
            subprocess.run(cmd, cwd=folder, stdout=f, stderr=subprocess.STDOUT, check=True)
    lib, host = c.paths(folder, c.OS)
    c.write(folder / "compiled.json", dict(start=sha(folder / "start.json"), lib=c.ledger.build_identity(lib),
            host=c.ledger.build_identity(host)))


def check(folder):
    s = c.load(folder / "start.json")
    b = c.load(folder / "compiled.json")
    require(s["inputs"] == sources() and s["origin"]["commit"] == c.REV and
            s["engine"] == c.variant.files(folder / "source/engine") and
            all((folder / "driver" / n).read_bytes() == v.encode() for n, v in driver().items()) and
            s["patch"] == sha(folder / "model.patch") and b["start"] == sha(folder / "start.json"), "seed build")
    for which, sub in (("host", "host"), ("lib", "build")):
        stamp = b[which]
        file = folder / sub / stamp["binary_subdirectory"] / stamp["file"]
        require(stamp["sha256"] == sha(file), "wrong binary")


def evidence(folder, mode):
    run = folder / mode
    raw = (run / "abi.bin").read_bytes()
    ref = c.prior(folder.name)
    require(not (run / "stderr.log").stat().st_size and
            (run / "observed.bin").stat().st_size == 2 * 56 * c.STEPS, "incomplete seed run")
    if mode in ("base", "self"):
        require(raw == ref, "ABI changed")
    require([s for _, s, _ in c.parts(raw)] == [s for _, s, _ in c.parts(ref)], "public state")
    names = ["observed.bin", "stderr.log", "abi.bin"]
    for w in WIDTHS:
        names.append(w + ".out")
        if mode != "base":
            names.append(w + ".in")
            require((run / (w + ".in")).read_bytes() == (run / (w + ".out")).read_bytes(), "transfer")
    return dict(compiled=sha(folder / "compiled.json"), files={n: sha(run / n) for n in names})


def observe(folder, mode):
    run = c.ledger.location(mode, folder)
    if mode == "base":
        run.mkdir()
    else:
        require(all((run / (w + ".in")).is_file() for w in WIDTHS), "seed missing")
    lib, host = c.paths(folder, c.OS)
    with (run / "abi.bin").open("xb") as out, (run / "stderr.log").open("xb") as log:
        subprocess.run([host, lib, "3"], stdout=out, stderr=log, cwd=run, check=True)
    c.write(run / "done.json", evidence(folder, mode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("modes", nargs="+")
    args = parser.parse_args()
    folder = c.ledger.location(args.name, c.ROOT) / "seed" / c.OS
    if args.modes[0] == "build":
        build(folder)
        args.modes.pop(0)
    check(folder)
    for mode in args.modes:
        observe(folder, mode)
        print(mode, sha(folder / mode / "done.json"))
