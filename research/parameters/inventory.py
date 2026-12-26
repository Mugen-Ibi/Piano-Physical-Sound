"""Audit preparation coefficients and map numeric source literals to model families.

Run as python -m research.parameters.inventory from the project root.
The source scan is deliberately lexical. A numeric literal can be an
index or a formula constant, and some parameters are whole functions.
"""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import math
from pathlib import Path
import re
import subprocess

from research.framework.provenance import digest, write_new

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASIS = {"law", "literature", "measurement", "estimate", "design", "numeric",
         "voicing", "empirical", "unknown", "simulation", "interface"}
FIT = {"input", "design", "ablate", "fit", "derived"}
NUMBER = re.compile(r"(?<![\w.])(?:0x[0-9A-Fa-f]+|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)[fFuUlL]*\b")
HIDDEN = re.compile(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', re.S)


def need(ok, message):
    if not ok:
        raise ValueError(message)


def table(name, key):
    with (HERE / name).open(encoding="utf8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    result = {}
    for row in rows:
        need(None not in row and all(row.values()) and row[key] not in result, f"Bad row {row}")
        result[row[key]] = row
    return result


def catalog():
    families = table("families.tsv", "family")
    for f in families.values():
        need(f["basis"] in BASIS, f["basis"])
        need((ROOT / "docs" / f["evidence"]).is_file(), f["evidence"])
    quantities = table("quantities.tsv", "name")
    for q in quantities.values():
        need(q["family"] in families and q["fit"] in FIT, q["name"])
        for d in q["depends"].split(","):
            need(d in quantities or d in {"event", "CC67", "control", "48000"}, f"Unknown input {d}")
        allowed(1., q["domain"])  # also validates the grammar
    return families, quantities


def allowed(x, domain):
    if domain == "finite":
        return math.isfinite(x)
    if ".." in domain:
        a, b = map(float, domain.split(".."))
        need(math.isfinite(a) and math.isfinite(b) and a <= b, domain)
        return a <= x <= b
    match = re.fullmatch(r"(>=|>)(-?\d+(?:\.\d+)?)", domain)
    need(match, domain)
    threshold = float(match[2])
    return math.isfinite(x) and (x > threshold if match[1] == ">" else x >= threshold)


def regions(lines, specs):
    anchors = {}
    for family, marker in specs:
        if marker == "^":
            starts = [1]
        else:
            starts = [i for i, line in enumerate(lines, 1) if marker in line]
        need(len(starts) == 1 and starts[0] not in anchors, f"Missing or ambiguous anchor {family} {marker}")
        anchors[starts[0]] = family
    need(1 in anchors, "Missing default family")
    return anchors


def scan(engine, families, stream):
    by_file = defaultdict(list)
    for f in families.values():
        by_file[f["file"]].append((f["family"], f["start"]))
    files = {p.relative_to(engine).as_posix() for p in engine.rglob("*")
             if p.suffix in {".cpp", ".h", ".inc", ".hpp", ".c", ".inl", ".cu"}}
    need(files == set(by_file), f"Inventory file set changed {files ^ set(by_file)}")
    result, numbers, floats = {}, Counter(), Counter()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow(["file", "line", "column", "family", "basis", "literal", "expression"])
    for path in sorted(files):
        text = (engine / path).read_text(encoding="utf8")
        info = result[path] = dict(sha256_lf=sha256(text.encode()).hexdigest())
        if path.endswith(".inc"):
            need(path == "acoustics/board.inc", path)
            values = [int(token) for line in text.splitlines() if not line.startswith("//")
                      for token in line.split(",") if token.strip()]
            need(values and len(values) % 4 == 0, "Bad plate matrix")
            info.update(values=len(values), channels=4, minimum=min(values), maximum=max(values))
            continue
        stripped = HIDDEN.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), text)
        original = text.splitlines()
        anchors = regions(original, by_file[path])
        info["regions"] = anchors
        for i, line in enumerate(stripped.splitlines(), 1):
            if i in anchors:
                family = anchors[i]
            for m in NUMBER.finditer(line):
                value = m[0].lower()
                numbers[family] += 1
                if not value.startswith("0x") and ("." in value or "e" in value or value.endswith("f")):
                    floats[family] += 1
                writer.writerow([path, i, m.start()+1, family, families[family]["basis"], m[0], original[i-1].strip()])
    return dict(files=result, literal_occurrences=dict(numbers), floating_occurrences=dict(floats),
                total=sum(numbers.values()), floating=sum(floats.values()))


def summary(grid, entries, spec):
    columns = entries.fieldnames
    need(columns and len(columns) == len(set(columns)) and set(columns) <= set(spec), "Unexpected columns")
    ranges = {}
    missing = Counter()
    last_key = 0
    keys = Counter()
    rows = 0
    for r in entries:
        need(None not in r and None not in r.values(), "Wrong row width")
        k = int(r["key"])
        if grid == "touch":
            count = keys[k]
            need((int(r["velocity"]), float(r["soft"]), float(r["brightness"])) ==
                 (count // 9 + 1, (count % 9 // 3) / 2, .5 + (count % 3) / 2), "Wrong touch grid")
        elif grid == "modes":
            need(int(r["n"]) == keys[k] + 1 and float(r["fn"]) <= 16000, "Wrong mode index or cutoff")
        need(k >= last_key, "Disordered keys")
        last_key = k
        keys[k] += 1
        rows += 1
        for name, token in r.items():
            absent = (name == "wire3" and k < 41) or (name == "wire2" and k < 29)
            if absent:
                need(not token, "Nonexistent wire")
                missing[name] += 1
                continue
            x = float(token)
            need(allowed(x, spec[name]["domain"]), f"Out of domain at {grid}/{rows}/{name} {x}")
            q = ranges.setdefault(name, dict(min=x, max=x, min_row=rows, max_row=rows))
            if x < q["min"]:
                q.update(min=x, min_row=rows)
            if x > q["max"]:
                q.update(max=x, max_row=rows)
    need(set(keys) == set(range(21, 109)), "Incomplete keyboard")
    if grid != "modes":
        need(set(keys.values()) == {1 if grid == "scale" else 127 * 9}, grid)
    return dict(rows=rows, ranges=ranges, missing=dict(missing))


def report(engine, executable, out):
    families, quantities = catalog()
    out.mkdir(parents=True)
    with (out / "literals.tsv").open("x", encoding="utf8", newline="") as stream:
        source = scan(engine, families, stream)
    data = dict(schema=1, catalog={p.name: digest(p) for p in (
        HERE / "families.tsv", HERE / "quantities.tsv", HERE / "coefficients.cpp", Path(__file__))},
        source=source, literals=digest(out / "literals.tsv"), families=len(families),
        spectrum=dict(Counter(x["basis"] for x in families.values())), grids={})
    if executable:
        data["executable"] = digest(executable)
        seen = set()
        for grid in ("scale", "modes", "touch"):
            sample = out / (grid + ".csv")
            payload = subprocess.check_output([executable, grid]).replace(b"\r\n", b"\n")
            sample.write_bytes(payload)
            table_data = summary(grid, csv.DictReader(io.StringIO(payload.decode("ascii"))), quantities)
            table_data["sha256_lf"] = digest(sample)
            data["grids"][grid] = table_data
            seen.update(table_data["ranges"])
            print(grid, table_data["rows"])
        need(seen == set(quantities), f"Coverage mismatch {seen ^ set(quantities)}")
    write_new(out / "catalog.json", data)
    print(len(source["files"]), "files", data["families"], "families", source["total"],
          "literals", source["floating"], "floating", len(quantities), "quantities")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--executable", type=Path, help="Native coefficients executable built from this source")
    a = parser.parse_args()
    report(ROOT / "engine", a.executable, a.out)
