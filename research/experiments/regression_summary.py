"""Audit the complete Windows CTest evidence shared by isolated engine experiments.

Compare the old archived harness, not the current checkout. The existing R38c/h
validators are immutable dependencies, since older reports pin their digests.
"""

import argparse
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import regression, variant
from research.reproduce import canonical

from .coupled.instrument import proof
from .coupled.precision_audio import report

EXE = "build/Release/atelier.exe"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def evidence(folder, engine):
    variant.verify(engine)
    identity = variant.identity(engine)
    identity.pop("changes")
    tests = proof.tests(folder, identity)
    del tests["seconds"]
    start = proof.read(folder / "start.json")
    tests["messages"] = report.failures(folder / "tests.xml", tests["issues"])
    check(variant.files(engine / "source/engine") == variant.files(folder / "engine"), "Different engine copy")
    config, build, ctest = start["commands"]
    junit = ctest.index("--output-junit") + 1
    check(Path(ctest[junit]) == (folder / "tests.xml").resolve(), "Wrong test log")
    check("-C" in ctest and ctest[ctest.index("-C") + 1] == "Release", "Release only")
    ctest[junit] = "tests.xml"
    # Keep the exact invocation digest locally reproducible. The worker count
    # may differ between test suites and is reported explicitly.
    path = folder / EXE
    return {
        "engine": identity,
        "suite": tests,
        "cli": ledger.build_identity(path),
        "command": canonical([config, build, ctest]),
        "workers": int(ctest[ctest.index("-j") + 1]),
        "harness": canonical({p: v for p, v in start["inputs"].items() if not p.startswith("engine/")}),
    }


def manifest(pairs):
    check(__debug__ and bool(pairs), "Assertions required and no empty sets")
    rows = {name: evidence(*paths) for name, paths in pairs.items()}
    check(
        len({r["suite"]["inputs"] for r in rows.values()}) == 1
        and len({r["harness"] for r in rows.values()}) == 1,
        "Changed non-engine files",
    )
    return {
        "protocol": {
            Path(p).stem: ledger.digest(p)
            for p in (__file__, regression.__file__, variant.__file__, proof.__file__, report.__file__)
        },
        "results": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("archive", "verify"))
    parser.add_argument("engines", type=Path)
    parser.add_argument("checks", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("names", nargs="+")
    args = parser.parse_args()
    check(
        len(args.names) == len(set(args.names))
        and all(name.isascii() and name.isalnum() for name in args.names),
        "Invalid engine names",
    )
    data = manifest({n: (args.checks / n, args.engines / n) for n in args.names})
    if args.mode == "archive":
        ledger.write_new(args.output, data)
    check(proof.read(args.output) == data, "Changed evidence")
    print(ledger.digest(args.output), {k: v["suite"]["issues"] for k, v in data["results"].items()})
