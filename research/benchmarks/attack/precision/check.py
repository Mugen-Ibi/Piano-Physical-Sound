"""R41b. Numerical audit only. Run with a new directory name under artifacts/rd07/fp41."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "next"))
import build as r41

SRC = "343395634626770e59993156249754617a36f763"
OUT = HERE.parents[3] / "artifacts/rd07/fp41"
WIRE = r41.PATH
MODELS = ("base", "carry", "both", "refresh")
variant, ledger = r41.variant, r41.ledger


def changes(model):
    original = variant.git("show", SRC + ":engine/" + WIRE).decode()
    start = original.index("        ContactSum projection;", original.index("    float hammer() {"))
    loop = original[start:original.index("        float freeCompression", start)]
    edits = r41.edits("both" if model == "refresh" else model)

    def edit(old, new):
        edits.append(variant.Edit(WIRE, old, new))

    if model == "refresh":
        edit("        ContactSum y, initial;", "        ContactSum y;")
        edit("            predictPoint(initial, i, strings, false);\n        }\n        predictedNext = sum(initial);",
             "        }")
        anchor = "        // With continuous full clearance both target losses are zero."
        edit(anchor, """        if (contact) {
            ContactSum initial;
            for (int i = 0; i < count; ++i)
                predictPoint(initial, i, S, false);
            predictedNext = sum(initial);
        }
""" + anchor)
    edit("namespace piano::physics {", """extern float fpSeed(int);
extern void fpObserve(int, float, float, float, float, unsigned);
namespace piano::physics {""")
    anchor = "        const float pressure = launchPressure(velocity);"
    edit(anchor, """        if (float seed = fpSeed(midi); midi == 21 && _mm_cvtsi128_si32(
                _mm_castps_si128(_mm_set_ss(seed))) != 0)
            simd::set(g[0].x[0], 0, seed);
""" + anchor)
    anchor = "        const float force = solveContact(input);"
    value = "sum(projection)" if model == "base" else "predictedNext"
    edit(anchor, anchor + "\n" + ("" if model == "base" else loop) +
         f"        fpObserve(midi, {value}, sum(projection), freeCompression, force, _mm_getcsr());")
    return edits


def build(root, model):
    root.mkdir(parents=True)
    source = variant.checkout(SRC, root / "tree")
    engine = root / "tree/engine"
    patch = variant.patch(engine, changes(model))
    (root / "instrument.diff").write_text(patch, encoding="utf8", newline="\n")
    with (root / "build.log").open("xb") as log:
        for cmd in (["cmake", "-S", str(HERE), "-B", "obj", "-A", "x64"],
                    ["cmake", "--build", "obj", "--config", "Release", "--target", "probe", "--parallel", "2"]):
            subprocess.run(cmd, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
    exe = root / "obj/Release/probe.exe"
    ledger.write_new(root / "manifest.json", dict(source=source, engine=variant.files(engine),
                     patch=ledger.digest(root / "instrument.diff"), binary=ledger.digest(exe)))
    return exe


def rows(exe):
    from itertools import product
    from io import BytesIO

    raw = BytesIO(subprocess.check_output([exe]))
    for width, flags, rounding, mode, seed in product(
        ("sse2", "avx2"), ("off", "daz", "ftz", "both"), ("nearest", "down", "up", "zero"),
        ("fixed", "strike", "split"), ("api", "subnormal", "normal")
    ):
        for stage, frames in zip(("launch", "shift", "continue", "return", "unshift", "stop", "reset", "replace"),
                                 (193, 1, 31, 65, 97, 7, 17, 64), strict=True):
            count, n = struct.unpack("<II", raw.read(8))
            r41.require(n == frames and 0 < count <= n * 4, "Invalid frame or trace count")
            contact = list(struct.iter_unpack("<5I", raw.read(20 * count)))
            samples = struct.unpack(f"<{n * 2}I", raw.read(n * 8))
            yield (width, flags, rounding, mode, seed, stage), contact, samples
    r41.require(not raw.read(1), "Trailing data")


def compare(base, candidate):
    records = []
    for (key, ref, out), (other, events, values) in zip(base, candidate, strict=True):
        r41.require(key == other, "Ordering changed")
        stats = dict(zip(("width", "flags", "round", "mode", "seed", "stage"), key, strict=True))
        stats.update(contacts=len(events), samples=len(values))
        if [x[0] for x in ref] != [x[0] for x in events]:
            stats["sequence"] = True
        if key[-1] not in ("continue", "return"):
            r41.require({x[0] for x in ref} == {21, 40, 64, 108}, "Missing key after strike")
        # Compare each key's ordinal within this call, even if another key retires early.
        for midi in (21, 40, 64, 108):
            a = [x for x in ref if x[0] == midi]
            b = [x for x in events if x[0] == midi]
            if len(a) != len(b):
                stats.setdefault("length", []).append([midi, len(a), len(b)])
            for i, (_, cached, live, free, force) in enumerate(b):
                def diff(name, x, y):
                    if x != y:
                        stats[name] = stats.get(name, 0) + 1
                        stats.setdefault("first_" + name, [midi, i, f"{x:08x}", f"{y:08x}"])

                diff("cache", live, cached)
                if i < len(a):
                    diff("prediction", a[i][2], cached)
                    diff("compression", a[i][3], free)
                    diff("force", a[i][4], force)
        for i, (x, y) in enumerate(zip(out, values, strict=True)):
            if x != y:
                stats["output"] = stats.get("output", 0) + 1
                stats.setdefault("first_output", [i, f"{x:08x}", f"{y:08x}"])
        records.append(stats)
    r41.require(len(records) == 2304, "Missing blocks")
    return records


def evaluate(root):
    from collections import Counter

    scripts = [HERE / x for x in ("check.py", "probe.cpp", "CMakeLists.txt")]
    scripts.extend(r41.HERE / x for x in ("build.py", "carry.inc", "first.inc"))
    scripts.append(Path(variant.__file__))
    result = dict(source=SRC, scripts={p.name: ledger.digest(p) for p in scripts}, cases={})
    fields = ("cache", "prediction", "compression", "force", "output", "length", "sequence")
    for model in MODELS:
        folder = root / model
        exe = folder / "obj/Release/probe.exe"
        manifest = json.loads((folder / "manifest.json").read_bytes())
        r41.require(manifest["source"]["commit"] == SRC and manifest["binary"] == ledger.digest(exe)
                    and manifest["engine"] == variant.files(folder / "tree/engine")
                    and manifest["patch"] == ledger.digest(folder / "instrument.diff"), "Changed build")
        if model == "base":
            base = list(rows(exe))
        records = compare(base, rows(exe))
        ledger.write_new(folder / "rows.json", records)
        summary = {}
        for row in records:
            group = "/".join(row[k] for k in ("width", "seed", "mode"))
            sums = summary.setdefault(group, Counter())
            sums.update(dict(blocks=1, samples=row["samples"], contacts=row["contacts"]))
            sums.update({f: int(f in row) for f in fields})
        result["cases"][model] = dict(summary=summary, rows=ledger.digest(folder / "rows.json"),
                                      manifest=ledger.digest(folder / "manifest.json"))
        print(model, {f: sum(f in row for row in records) for f in fields}, flush=True)
    ledger.write_new(root / "summary.json", result)
    for model in ("base", "refresh"):
        for stats in result["cases"][model]["summary"].values():
            r41.require(not any(stats[f] for f in fields), "Bit mismatch in " + model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    args = parser.parse_args()
    root = (OUT / args.name).resolve()
    r41.require(root.parent == OUT.resolve() and not root.exists(), "Choose a fresh run name")
    for model in MODELS:
        build(root / model, model)
    evaluate(root)
