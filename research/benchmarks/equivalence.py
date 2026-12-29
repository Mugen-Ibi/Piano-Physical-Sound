"""Verify retained buffers, demos and integration traces before comparing timings."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REF = ROOT / "research/measurements/architecture"
CASES = ("four", "seven", "default", "default48", "cap", "weak")


def require(test, message):
    if not test:
        raise ValueError(message)


def digest(path):
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def stable(value):
    return sha256(json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                             separators=(",", ":")).encode()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def traces(sse, avx):
    hashes = {}
    for target, folder in [("sse2", sse), ("avx2", avx)]:
        names = [case + ".csv" for case in CASES] + ["trace.json"]
        if target == "sse2":
            names.append("reference.csv")
        hashes[target] = {name: digest(folder / name) for name in names}
    return hashes


def snapshot(folder, ref):
    specimen = read(folder / "snapshot.json")
    for k in ("version", "fixture", "examples"):
        require(specimen[k] == ref[k], "Wrong fixture or examples " + k)
    actual = [{k: v for k, v in row.items() if k != "timing"} for row in specimen["buffers"]]
    control = [{k: v for k, v in row.items() if k != "timing"} for row in ref["buffers"]]
    require(actual == control, "Probe records differ")
    for row, data in zip(actual, specimen["buffers"], strict=True):
        stem = "-".join(map(str, row["case"]))
        raw = folder / (stem + ".f32")
        require(raw.stat().st_size == row["bytes"] and digest(raw) == row["sha256"], stem)
        require(data["timing"]["new_calls"] == 0, "Allocation " + stem)
    demos = specimen["examples"]
    for example in demos:
        for field, suffix in [("wav", ".wav"), ("midi", ".mid")]:
            name = Path(example["score"]).with_suffix(suffix)
            require(digest(folder / name) == example[field], f"Demo data changed {name}")
    return {"probe": specimen["probe"], "cli": specimen["cli"], "fixture": specimen["fixture"],
            "captures": len(actual), "new_calls": 0, "signal_bytes": sum(x["bytes"] for x in actual),
            "pairs": len(demos), "frames": sum(x["frames"] for x in demos),
            "buffer_records": stable(actual), "example_records": stable(demos)}


def grid(path, ref):
    data = read(path)
    for k in ("schema", "fixture", "buffers", "frames", "sweeps"):
        require(data[k] == ref[k], "Direct comparison failed " + k)
    return {k: data[k] for k in ("library", "version", "fixture", "buffers", "frames")} | {
        "groups": len(data["sweeps"]), "sweep_records": stable(data["sweeps"])}


def verify(args):
    paired = read(args.avx / "paired.json")
    require(paired == read(REF / "contact-a06.json"), "Force contacts or state retirement changed")
    require(all(x["unequal"] == x["retirementDiffFrames"] == 0 for x in paired), "Force consistency")
    observed = traces(args.sse, args.avx)
    require(observed == read(REF / "traces-a06.json"), "Force traces changed")
    source = {p.relative_to(args.source).as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
              for p in sorted((args.source / "engine").rglob("*")) if p.is_file()}
    require("engine/physics/strings.cpp" in source, "Incomplete source")
    return {"schema": 1, "experiment": args.name, "engine_lf": stable(source),
            "basis": {"snapshot": "A0", "grid": "A06", "contact": "A06"},
            "snapshot": snapshot(args.snapshot, read(REF / "before-signal.json")),
            "grid": grid(args.grid, read(REF / "grid-a06.json")),
            "contact": {"events": sum(x["events"] for x in paired), "unequal": 0,
                        "positive_force_frames": sum(x["forceFrames"] for x in paired),
                        "records": stable(paired), "traces": stable(observed)}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("grid", type=Path)
    parser.add_argument("sse", type=Path)
    parser.add_argument("avx", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--source", type=Path, default=ROOT)
    args = parser.parse_args()
    result = verify(args)
    with args.output.open("x", encoding="utf8", newline="\n") as out:
        json.dump(result, out, indent=2, ensure_ascii=False, allow_nan=False)
        out.write("\n")
    print("Exact match", result["experiment"], result["engine_lf"])
