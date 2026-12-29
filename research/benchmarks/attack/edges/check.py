"""Rebuild the pinned scalar contact pair without touching the engine tree."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
OUTPUT = ROOT / "artifacts/rd07/fp41/edges"
BASE = "343395634626770e59993156249754617a36f763"
TOOLS = "f2472981deaec0a7b2347112974b76f7cbf567f2"
TARGETS = "midpoint residual low high floor_mm bracket update".split()
WIDTHS = ("sse2", "avx2")


def require(test, why):
    if not test:
        raise ValueError(why)


def get(commit, path):
    return subprocess.check_output(["git", "show", commit + ":" + path], cwd=ROOT).decode()


def put(path, body):
    path.write_bytes(body.encode())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replace(source, anchor, new):
    require(source.count(anchor) == 1, anchor)
    return source.replace(anchor, new)


def prepare(folder):
    base = get(BASE, "engine/numerics/contact.h")
    insert = get(TOOLS, "benchmarks/attack/next/first.inc").rstrip()
    first = replace(base, "        for (int it = 0; it < 7; ++it) {", insert)
    mutant = replace(first, "firstResidual < .00002f", "firstResidual <= .00002f")
    for name, header in [("base", base), ("first", first), ("mutant", mutant)]:
        put(folder / (name + ".h"), header)
        put(folder / (name + ".cpp"), f"""#include "{name}.h"
#include "api.h"
Result {name}(const Contact &input) {{
    piano::physics::ContactTrace stats;
    float force = piano::physics::solveContact(input, stats);
    float plain = piano::physics::solveContact(input);
    return {{std::bit_cast<Bits>(force), std::bit_cast<Bits>(plain), stats.iterations, stats.stalls}};
}}
""")
    old = get(TOOLS, "benchmarks/attack/next/solver.cpp")
    body = old[old.index("    std::mt19937"):old.index("    std::printf")]
    put(folder / "original.inc", replace(body, "return 1;", "std::abort();"))


def read_rows(raw):
    summaries = {}
    differences = {}
    names = "total failures no_contact single seven stalls at_limit zero".split()
    detail = "force plain iterations stalls".split()
    for line in raw.splitlines():
        kind, group, csr, *values = line.split(",")
        key = group, csr
        if kind == "difference":
            require(key not in differences and len(values) == 18, line)
            differences[key] = dict(index=int(values[0]), input=values[1:8],
                                    base=dict(zip(detail, values[8:12])),
                                    compared=dict(zip(detail, values[12:16])),
                                    after=values[16:])
        else:
            require(kind == "summary" and key not in summaries, line)
            row = dict(zip(names, map(int, values[:8])), group=group, mxcsr=csr)
            require(len(values) == (8 if group == "original" else 29), line)
            if group != "original":
                counts = list(map(int, values[8:]))
                row["coverage"] = {t: counts[i*3:i*3+3] for i, t in enumerate(TARGETS)}
            summaries[key] = row
    expected = {(g, f"{0x1f80 | r << 13 | f:04x}") for g in ("original", "edges")
                for r in range(4) for f in (0, 64, 32768, 32832)}
    require(set(summaries) == expected | {("mutant", "1f80")}, "missing environments")
    require(set(differences) == {k for k, v in summaries.items() if v["failures"]}, "missing witness")
    for key, diff in differences.items():
        summaries[key]["first_difference"] = diff
    return list(summaries.values())


def validate(rows):
    for row in rows:
        if row["group"] == "mutant":
            diff = row.get("first_difference", {})
            require(row["total"] == row["failures"] == 1 and row["coverage"]["residual"][1] == 1
                    and diff["base"]["force"] != diff["compared"]["force"]
                    and diff["compared"]["force"] == "00000000", "mutant escape")
            continue
        require(row["failures"] == 0, str(row))
        if row["group"] == "original":
            require(row["total"] == 1000000, "missing original inputs")
            for key in ("no_contact", "single", "seven", "stalls", "at_limit"):
                require(row[key] > 0, key)
        else:
            require(row["total"] == 100035, "missing boundary inputs")
            if row["mxcsr"] != "1f80":
                continue
            for target, counts in row["coverage"].items():
                require(min(counts) > 0, (target, counts))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("trial")
    args = parser.parse_args()
    require(re.fullmatch("[a-zA-Z0-9_-]+", args.trial), "new output name required")
    folder = OUTPUT / args.trial
    folder.mkdir(parents=True)
    prepare(folder)
    windows = sys.platform == "win32"
    with (folder / "build.log").open("wb") as log:
        for cmd in [["cmake", "-S", str(HERE), "-B", str(folder),
                     *(["-A", "x64"] if windows else ["-DCMAKE_BUILD_TYPE=Release"])],
                    ["cmake", "--build", str(folder), "--config", "Release", "--parallel", "1"]]:
            subprocess.run(cmd, check=True, stdout=log, stderr=subprocess.STDOUT, cwd=folder)
    rows = {}
    executables = {}
    for width in WIDTHS:
        exe = folder / ("Release/edges_" + width + ".exe" if windows else "edges_" + width)
        executables[width] = digest(exe)
        raw = subprocess.check_output([str(exe)], cwd=folder)
        (folder / (width + ".csv")).write_bytes(raw)
        rows[width] = read_rows(raw.decode())
    put(folder / "rows.json", json.dumps(rows, indent=2) + "\n")
    files = [p for p in folder.iterdir() if p.suffix in {".cpp", ".inc", ".h", ".csv", ".json"}]
    sources = ["CMakeLists.txt", "api.h", "edges.cpp", "check.py", "plan.md"]
    manifest = dict(base=BASE, tools=TOOLS, binaries=executables,
                    source={s: digest(HERE/s) for s in sources}, artifacts={p.name: digest(p) for p in files})
    put(folder / "manifest.json", json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    historical = json.loads(get(TOOLS, "measurements/rd07/first-step-proof.json"))["base"]
    for width, items in rows.items():
        validate(items)
        original = next(x for x in items if x["group"] == "original" and x["mxcsr"] == "1f80")
        old = historical["check_" + width]
        print(width, sum(x["total"] for x in items if x["group"] != "mutant"),
              "matched, R41 counters:", {k: original[k] - v for k, v in old.items()})


if __name__ == "__main__":
    main()
