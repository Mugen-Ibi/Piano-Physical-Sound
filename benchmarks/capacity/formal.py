"""A03 historical build matrix. Default: validate files and the wire format only."""
import argparse
import io
import subprocess
import sys

from build import A0, HERE, WORK, digest
from cases import Case, events
from run import encode, execute, validate
from stats import EMPTY

REVISIONS = {
    "a0v2": A0,
    "a04v2": "ede66336a7f3370d5963f967f16bdf1d5f10a207",
    "a06v2": "8962d46b775259534493ae71c3b760b2e27974b0",
    "a05": "e8249c88699263850e383c1ac2ed8f737984c30b",
    "a08": "aaebd9c90c5055c981a6099324854b6dfb72583a",
    "a0s2": A0,
}
AVX = ("a0v2", "a04v2", "a06v2", "a05", "a08")
SSE = ("a0s2", "a06v2", "a05", "a08")
MAIN = ("a0v2", "a08")
PLAN = (
    ("compat", 1, AVX),
    ("compat", 1, SSE),
    ("daily", 20, MAIN),
    ("daily", 20, ("a06v2", "a05")),
    ("daily", 20, ("a05", "a08")),
    ("grid", 6, MAIN),
    ("long", 4, MAIN),
    ("cache", 6, MAIN),
    ("daily", 6, ("a0s2", "a08")),
    ("grid", 2, ("a0s2", "a08")),
)


def preflight():
    paths = {k: WORK / k / "bin/Release/capacity.exe" for k in REVISIONS}
    for name, meta in validate(paths).items():
        folder = WORK / name
        if (meta["revision"] != REVISIONS[name] or meta["archive"] != digest(folder / "source.tar")
                or meta["builder"] != digest(HERE / "build.py")
                or meta["score"] != digest(folder / "tree/examples/echo.piano")
                or ("patch" in meta) != (name == "a0s2")):
            raise ValueError(f"Incorrect build: {name}")
        if name == "a0s2" and digest(folder / "tree/src/piano.cpp") != meta["patch"]["result"]:
            raise ValueError("Wrong SSE control")
    case = Case("chord", 96000, 32, 1, 32)
    data = encode(case, list(events(case, [])))
    clocks = set()
    for backend, names in (("avx2", AVX), ("sse2", SSE)):
        reference = None
        for name in names:
            trace = io.BytesIO()
            meta, samples, signal = execute(paths[name], backend, case, data, trace)
            clocks.add((meta["msvc"], meta["hz"]))
            if (len(samples) != case.blocks or len(meta["empty"]) != EMPTY
                    or (reference is not None and signal != reference)):
                raise ValueError(f"Wire or output mismatch: {name}")
            reference = signal
        print(backend, *names, "OK")
    if len(clocks) != 1:
        raise ValueError("MSVC or QPC frequency differs")
    print("MSVC, QPC Hz:", clocks.pop())


def commands(prefix):
    if not prefix or not all(c.isalnum() or c in "-_" for c in prefix):
        raise ValueError("Choose a new local prefix")
    for suite, repeats, names in PLAN:
        backend = "sse2" if names[0] == "a0s2" else "avx2"
        dest = "-".join((prefix, suite, names[0], names[-1]))
        if (WORK / dest).exists():
            raise FileExistsError(dest)
        yield [sys.executable, "-B", str(HERE / "run.py"), suite, dest, *names,
               "--backend", backend, "--repeats", str(repeats), "--seed", "703"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", metavar="PREFIX", help="Run the full plan in new folders")
    args = parser.parse_args()
    preflight()
    if args.measure is not None:
        jobs = list(commands(args.measure))
        for cmd in jobs:
            print(*cmd, flush=True)
            subprocess.run(cmd, check=True)
