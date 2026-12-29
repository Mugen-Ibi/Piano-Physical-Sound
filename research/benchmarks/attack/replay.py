"""R31 timing and force validation against the standalone engine, Windows x64."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from research.framework import provenance as ledger, variant
from research.tools import first_block as fb

ARCHIVE = ROOT/"research/measurements/rd07/first-block.json"
KINDS = ("full", "record", "sse_record", "edges", "sse_edges")
VERSIONS = ("base", "candidate")
WIRE = "physics/strings.cpp"


def r31_edits():
    """Translate the original R30-only diff, requiring every hunk to apply once."""
    record = json.loads(ARCHIVE.read_bytes())
    patch = record["patch"]
    if sha256(patch.encode()).hexdigest() != record["sha256"]["candidate.patch"]:
        raise ValueError("Unexpected R31 patch")
    patch = (patch.replace("__forceinline", "ATELIER_FORCE_INLINE")
             .replace("BridgeField &field, Rail rail)", "BridgeField &field, Rail rail = Rail::other)")
             .replace("lane(", "simd::get("))
    chunks = re.split(r"^@@[^\n]+\n", patch, flags=re.M)[1:]
    if len(chunks) != 7:
        raise ValueError("Incomplete R31 hunks")
    changes = []
    for chunk in chunks:
        lines = chunk.splitlines(keepends=True)
        if any(line[0] not in " +-" for line in lines):
            raise ValueError("Unknown change")
        source, replacement = ("".join(x[1:] for x in lines if x[0] in signs) for signs in (" -", " +"))
        changes.append(variant.Edit(WIRE, source, replacement))
    return changes


def record_model(model):
    return fb.replace(model, "        const float force = solveContact(input);",
                      """        ContactTrace stats;
        const float force = solveContact(input, stats);
        tape[cursor++] = {freeCompression, force, midi, stats.iterations};""")


def driver():
    files = (Path(__file__).resolve(), HERE/"CMakeLists.txt", ROOT/"research/tools/first_block.py",
             ROOT/"tests/first_block.cpp", ROOT/"tests/first_block_edges.cpp")
    return {p.relative_to(ROOT).as_posix(): ledger.digest(p) for p in files}


def build(folder, ref, r31=False, jobs=2):
    root = folder.resolve()
    root.mkdir(parents=True)
    started, instruments = time.monotonic(), driver()
    revision = variant.checkout(ref, root/"tree")
    engine = root/"tree/engine"
    diff = variant.patch(engine, r31_edits() if r31 else [])
    (root/"patch.diff").write_text(diff, encoding="utf8", newline="\n")
    traced = root/"first_strings.cpp"
    traced.write_text(record_model((engine/WIRE).read_text(encoding="utf8")), encoding="utf8", newline="\n")
    commands = [["cmake", "-S", str(HERE), "-B", "obj", "-A", "x64", "-DATELIER_MODEL_DIR="+str(engine)],
                ["cmake", "--build", "obj", "--config", "Release", "--parallel", str(jobs)]]
    with (root/"build.log").open("xb") as stream:
        for command in commands:
            subprocess.run(command, cwd=root, stdout=stream, stderr=subprocess.STDOUT, check=True)
    if instruments != driver():
        raise ValueError("Driver changed while building")
    report = dict(schema=1, built=ledger.timestamp(), source=revision, tree=variant.files(engine),
                  probe=instruments, commands=commands, seconds=time.monotonic()-started,
                  instrumented=ledger.digest(traced), patch=ledger.digest(root/"patch.diff"),
                  r31=ledger.digest(ARCHIVE) if r31 else None,
                  binaries={n: ledger.build_identity(fb.exe(root, n)) for n in KINDS})
    ledger.write_new(root/"build.json", report)
    verify(root)
    print(root, report["tree"][WIRE])


def verify(folder):
    report = json.loads((folder/"build.json").read_bytes())
    if (report["probe"] != driver() or report["tree"] != variant.files(folder/"tree/engine")
            or ledger.digest(folder/"patch.diff") != report["patch"] or
            report["instrumented"] != ledger.digest(folder/"first_strings.cpp") or
            any(ledger.digest(fb.exe(folder, n)) != report["binaries"][n]["sha256"] for n in KINDS)):
        raise ValueError(f"Changed instrument or driver {folder}")
    return report


def inputs(trees):
    identity = {label: verify(tree) for label, tree in trees.items()}
    a, b = (identity[k] for k in VERSIONS)
    if (a["source"] != b["source"] or a["r31"] is not None or b["r31"] != ledger.digest(ARCHIVE)
            or a["tree"].keys() != b["tree"].keys()
            or {p for p in a["tree"] if a["tree"][p] != b["tree"][p]} != {WIRE}):
        raise ValueError("Expected a controlled R31 pair")
    reference = (trees["base"]/"tree/engine"/WIRE).read_text(encoding="utf8")
    for edit in r31_edits():
        reference = edit.apply(reference)
    if reference != (trees["candidate"]/"tree/engine"/WIRE).read_text(encoding="utf8"):
        raise ValueError("R31 reconstruction differs")
    options = [info["binaries"]["full"]["observed_cmake"] for info in identity.values()]
    if not options[0] or options[0] != options[1]:
        raise ValueError("Non-comparable build flags")
    return {label: dict(manifest=ledger.digest(tree/"build.json"), source=identity[label]["source"],
                        patch=identity[label]["patch"], strings=identity[label]["tree"][WIRE],
                        binary=identity[label]["binaries"]["full"]["sha256"])
            for label, tree in trees.items()}


def validate(trees, out):
    initial = inputs(trees)
    started = ledger.timestamp()
    with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
        proof = fb.proof(trees, Path(scratch))
        edges = fb.edges(trees, Path(scratch), False)
    if initial != inputs(trees):
        raise ValueError("Changed build")
    ledger.write_new(out, dict(schema=1, inputs=initial, scripts=driver(), started=started,
                               ended=ledger.timestamp(), proof=proof, edges=edges))


def locked(path, trees):
    report = json.loads(path.read_bytes())
    expected = set(fb.cases())
    grid = set((rate, kind, part) for rate in (44100, 48000, 96000)
               for kind in ("edges", "sse_edges") for part in range(6))
    completed = {(r["rate"], r["kind"], r["partition"]) for r in report["edges"]}
    if (report["inputs"] != inputs(trees) or report["scripts"] != driver() or
            grid != completed or len(report["edges"]) != len(grid) or
            len(report["proof"]) != len(expected)*3 or
            {(tuple(p["case"]), p["kind"]) for p in report["proof"]} !=
            {(case, kind) for case in expected for kind in KINDS[:3]}):
        raise ValueError("Missing or changed proof")
    return {tuple(row["case"]): row["sha256"] for row in report["proof"] if row["kind"] == "full"}


def inspect(raw, count):
    lines = raw.splitlines()
    hz, n = map(int, lines[0].split())
    if n != count or len(lines) != count+1 or hz <= 0:
        raise ValueError("Changed timer")
    samples = [list(map(int, l.split())) for l in lines[1:]]
    if any(len(s) != 2*len(fb.METRICS) or min(s) < 0 or not sum(s[:4]) for s in samples):
        raise ValueError("Invalid measurement")
    return hz, samples


def schedule(repeats, count, seed):
    if repeats < 2 or repeats % 2 or not 2 <= count <= 128:
        raise ValueError("Even number of pairs and at least two trials required")
    rng = random.Random(seed)
    cases = list(fb.cases())
    rng.shuffle(cases)
    return [dict(case=list(c), order=list(pair), index=i) for c in cases
            for i, pair in enumerate(fb.order(VERSIONS, repeats, rng))]


def record(trees, proof, directory, repeats, count, seed):
    jobs = schedule(repeats, count, seed)
    signals = locked(proof, trees)
    directory.mkdir(parents=True)
    manifest = dict(schema=1, started=ledger.timestamp(), inputs=inputs(trees), scripts=driver(),
                    host=ledger.environment(), count=count, seed=seed, repeats=repeats,
                    proof=ledger.digest(proof), jobs=jobs)
    ledger.write_new(directory/"plan.json", manifest)
    clocks = set()
    with tempfile.TemporaryDirectory(dir=directory) as tmp, (directory/"raw.jsonl").open(
            "x", encoding="utf8", newline="\n") as log:
        audio, tape = Path(tmp)/"signal.bin", Path(tmp)/"tape.bin"
        for job in jobs:
            case = tuple(job["case"])
            for label in job["order"]:
                data = subprocess.check_output([fb.exe(trees[label], "full"), *map(str, case), str(count),
                                                "0", audio, tape])
                hz, samples = inspect(data, count)
                clocks.add(hz)
                if len(clocks) != 1 or ledger.digest(audio) != signals[case]:
                    raise ValueError("Different audio or clock in formal run")
                print(json.dumps(dict(label=label, **job, hz=hz, audio=signals[case], raw=samples)),
                      file=log, flush=True)
            if job["index"]+1 == repeats:
                print(case, "ok", flush=True)
    if manifest["inputs"] != inputs(trees) or signals != locked(proof, trees):
        raise ValueError("Changed test")
    ledger.write_new(directory/"done.json", dict(ended=ledger.timestamp(), plan=ledger.digest(directory/"plan.json"),
                                                 raw=ledger.digest(directory/"raw.jsonl")))


def describe(x):
    y = sorted(x)
    n = len(y)
    return dict(mean=statistics.fmean(y), median=statistics.median(y), maximum=max(y),
                p95=y[math.ceil(.95*n)-1], p99=y[math.ceil(.99*n)-1], p999=y[math.ceil(.999*n)-1])


def metrics(sample):
    if fb.METRICS[4:6] != ("transition", "tail"):
        raise ValueError("Unexpected first-block phases")
    return dict(cycles=sample[0]+sample[2], ticks=sample[1]+sample[3],
                transition_cycles=sample[8], tail_cycles=sample[10])


def stats(runs, block):
    values = defaultdict(list)
    missed = []
    late = 0
    for r in runs:
        before = late
        row = defaultdict(list)
        for sample in r["raw"]:
            values_by_phase = metrics(sample)
            ticks = values_by_phase.pop("ticks")
            for key, value in values_by_phase.items():
                row[key].append(value)
            row["us"].append(1.e6*ticks/r["hz"])
            late += ticks*fb.RATE > block*r["hz"]
        missed.append(late-before)
        for key, series in row.items():
            values[key].extend(series)
            values["warm_"+key].append(statistics.median(series[1:]))
            values["cold_"+key].append(series[0])
    return dict(calls=len(values["us"]), late=late, by_run=missed, data={k: describe(v) for k, v in values.items()})


def analyze(directory, proof, trees):
    signals = locked(proof, trees)
    end = json.loads((directory/"done.json").read_bytes())
    start = json.loads((directory/"plan.json").read_bytes())
    if (end["raw"] != ledger.digest(directory/"raw.jsonl") or end["plan"] != ledger.digest(directory/"plan.json")
            or start["inputs"] != inputs(trees) or start["proof"] != ledger.digest(proof)
            or start["scripts"] != driver()
            or start["jobs"] != schedule(start["repeats"], start["count"], start["seed"])):
        raise ValueError("Changed trial")
    grid = defaultdict(lambda: defaultdict(list))
    rows = [json.loads(s) for s in (directory/"raw.jsonl").read_text(encoding="utf8").splitlines()]
    actual = iter(rows)
    for job in start["jobs"]:
        for name in job["order"]:
            row = next(actual)
            case = tuple(job["case"])
            if (any(row[k] != value for k, value in job.items()) or row["label"] != name or
                    row["audio"] != signals[case] or len(row["raw"]) != start["count"]):
                raise ValueError("Changed job")
            grid[case][name].append(row)
    if (next(actual, None) is not None or set(grid) != set(signals) or
            len({r["hz"] for r in rows}) != 1 or len(rows) != 2*len(grid)*start["repeats"]):
        raise ValueError("Wrong number of jobs or clocks")
    out = []
    for case, runs in grid.items():
        by_version = {name: stats(runs[name], case[1]) for name in VERSIONS}
        fields = ("cycles", "us", "transition_cycles", "tail_cycles")
        def medians(r):
            xs = [metrics(x) for x in r["raw"][1:]]
            # Both builds share the same timer frequency. Ratios of ticks equal ratios of durations.
            return [statistics.median(x["ticks" if k == "us" else k] for x in xs) for k in fields]
        deltas = [[100*(b/a-1) for a, b in zip(medians(x), medians(y), strict=True)]
                  for x, y in zip(runs["base"], runs["candidate"], strict=True)]
        out.append(dict(case=case, paired={k: fb.quartiles(v) for k, v in zip(
            fields, zip(*deltas), strict=True)}, **by_version))
    return dict(schema=2, phases={"transition_cycles": [1152, 4992], "tail_cycles": [4992, 6144]},
                **{k: start[k] for k in ("started", "inputs", "host", "scripts", "proof", "count",
                                                  "seed", "repeats")}, capture=end, cases=out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="step", required=True)
    b = commands.add_parser("build")
    b.add_argument("folder", type=Path)
    b.add_argument("ref")
    b.add_argument("--r31", action="store_true")
    for action in ("proof", "record", "report"):
        c = commands.add_parser(action)
        c.add_argument("base", type=Path)
        c.add_argument("candidate", type=Path)
        c.add_argument("proof", type=Path)
        if action != "proof":
            c.add_argument("directory", type=Path)
        if action == "record":
            c.add_argument("--repeats", type=int, default=12)
            c.add_argument("--count", type=int, default=7)
            c.add_argument("--seed", type=int, default=3109)
        if action == "report":
            c.add_argument("out", type=Path)
    a = p.parse_args()
    if a.step == "build":
        build(a.folder, a.ref, a.r31)
    else:
        instruments = dict(base=a.base, candidate=a.candidate)
        if a.step == "proof":
            validate(instruments, a.proof)
        elif a.step == "record":
            record(instruments, a.proof, a.directory, a.repeats, a.count, a.seed)
        else:
            ledger.write_new(a.out, analyze(a.directory, a.proof, instruments))
