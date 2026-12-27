"""Check the complete A03 outputs and identify the active render paths of the linked engine."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import prepare as prep

p, cap, read, require = prep.p, prep.capture, prep.read, prep.require
q = cap.q
PANELS = ("cold", "short", "long")
LABELS = ("initial/post1", "initial/post2", "later/post1", "later/post2")


class IgnoreClocks:
    def write(self, data):
        return len(data)


def reference(root):
    source = read(root / "prepare.json")
    locked = read(root / "inputs.json")
    require(
        source["id"] == "A12b"
        and source["sources"]["trees"][0] == "3810c9132c875455335fa9fff13b930e68a8db35"
        and locked["plan"] == p.digest(root / "prepare.json"),
        "Require the A12b control",
    )
    result = {}
    ids = {}
    for name in PANELS:
        path = root / name / "summary.json"
        saved = read(path)
        require(
            saved["id"] == "A12b"
            and saved["plan"]["identity"]["lock"] == p.digest(root / "inputs.json")
            and saved["plan"]["design"]["inputs"] == q.inputs(name),
            "Different A03 inputs",
        )
        ids[name] = p.digest(path)
        for r in saved["cases"]:
            if r["backend"] == "avx2":
                require(result.setdefault(r["name"], r["digest"]) == r["digest"], "Different parent PCM")
    require(len(result) == 10, "Incomplete earlier observations")
    return {"hashes": ids, "pcm": result, "build": p.digest(root / "inputs.json")}


def prepare(root, earlier, jobs):
    root.mkdir(parents=True)
    marker = {
        "design": prep.material(),
        "start": p.timestamp(),
        "cpu": p.environment(),
        "parallel": jobs,
        "references": reference(earlier),
        "disassembler": p.digest(shutil.which("llvm-objdump")),
    }
    p.write_new(root / "start.json", marker)
    work = [(name, v) for name in prep.PARENTS for v in prep.ARMS]
    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(lambda t: prep.compile_one(root, *t), work))
    check = prep.verification(root)
    p.write_new(
        root / "builds.json", {"engines": check, "end": p.timestamp(), "start": p.digest(root / "start.json")}
    )


def verified(root, earlier):
    first = read(root / "start.json")
    saved = read(root / "builds.json")
    require(
        saved["start"] == p.digest(root / "start.json")
        and saved["engines"] == prep.verification(root)
        and reference(earlier) == first["references"],
        "Changed panel or programs",
    )
    return first, saved


def visits(items, known):
    partitions = {k: {} for k in LABELS}
    for point in items:
        require(
            len(point) == 8 and all(type(i) is int and i >= 0 for i in point), "Negative or incomplete counter"
        )
        slot, u, loss, blow, n, g, c, h = point
        path = f"{u}.{loss}.{blow}"
        require(slot < len(LABELS) and path in known, "Unexpected render path")
        tab = partitions[LABELS[slot]]
        require(
            path not in tab and 0 < n <= g and c <= n and c <= h <= g and h - c <= g - n and (not c) == (not h),
            "Inconsistent counts",
        )
        tab[path] = [n, g, c, h]
    result = {}
    for i, (label, tab) in enumerate(partitions.items()):

        def add(paths, tab=tab):
            return [sum(tab[k][col] for k in paths) for col in range(4)]

        total = add(tab)
        selected = add(set(prep.UNIFORM) & set(tab))
        require(total[0] == 88 * 64 * (119 if i >= 2 else 1), "Unexpected post-attack key sample count")
        result[label] = {
            "paths": tab,
            "total": total,
            "four": selected,
            "group_fraction": selected[1] / total[1],
            "majority": 2 * selected[1] > total[1],
            "by_step": selected[0] / total[0],
        }
    return result


def schedule():
    for family in PANELS:
        for name, case in q.profiles(family).items():
            events = q.events(name, case)
            score = q.run.encode(case, events)
            require(q.sha(score) == q.inputs(family)[name], "Stimulus changed")
            yield name, case, score


def with_cpu(flags):
    first, ext, xcr = flags
    mask = sum(1 << b for b in (5, 16, 17, 28, 30, 31))
    native = sum(1 << b for b in (12, 27, 28))
    return first & native == native and ext & mask == mask and xcr & 0xE6 == 0xE6


def analyze(row, case, signature, expected, score, arm, paths):
    meta = row["meta"]
    cap.validate(meta, case, "avx2")
    require(
        row["executable"] == signature
        and row["pcm"] == expected
        and row["input"] == q.sha(score)
        and with_cpu(meta["isa"]),
        "Execution drift",
    )
    target = case.mode == "repeat" and arm == "meter"
    require(
        ("path_calls" in meta) == (arm == "meter") and bool(meta.get("path_calls")) == target,
        "Missing traversal counters or leaked diagnostic",
    )
    return visits(meta["path_calls"], paths) if target else None


def run(root, earlier, jobs):
    initial, builds = verified(root, earlier)
    path = root / "capture"
    path.mkdir()
    p.write_new(
        path / "start.json", {"time": p.timestamp(), "parallel": jobs, "builds": p.digest(root / "builds.json")}
    )

    def one(parent, arm):
        tag = parent + "-" + arm
        exe = prep.binary(root / parent / arm)
        program = builds["engines"][parent][arm]["executable"]
        paths = builds["engines"][parent]["base"]["static"]["path_counts"]
        with (path / (tag + ".jsonl")).open("x", encoding="utf8", newline="\n") as log:
            for name, case, score in schedule():
                require(p.digest(exe) == program, "Binary changed")
                meta, samples, wave = q.run.execute(exe, "avx2", case, score, IgnoreClocks())
                require(len(samples) == case.blocks and len(meta["empty"]) == q.stats.EMPTY, "Signal layout")
                # No clocks from this non-dedicated phase enter a timing comparison.
                record = {
                    "name": name,
                    "input": q.sha(score),
                    "pcm": q.sha(wave),
                    "executable": program,
                    "meta": {
                        k: meta[k]
                        for k in ("backend", "playback", "peak", "msvc", "hz", "isa", "path_calls")
                        if k in meta
                    },
                }
                print(json.dumps(record, separators=(",", ":"), allow_nan=False), file=log, flush=True)
                analyze(record, case, program, initial["references"]["pcm"][name], score, arm, paths)
                require(p.digest(exe) == program, "Changed after replay")
                del wave, samples
                if case.mode == "repeat":
                    print(tag, name, flush=True)
        return tag, p.digest(path / (tag + ".jsonl"))

    with ThreadPoolExecutor(jobs) as pool:
        hashes = dict(pool.map(lambda x: one(*x), [(s, v) for s in prep.PARENTS for v in prep.ARMS]))
    require(verified(root, earlier) == (initial, builds), "Inputs changed")
    p.write_new(
        path / "end.json", {"time": p.timestamp(), "hashes": hashes, "start": p.digest(path / "start.json")}
    )


def report(root, earlier):
    start, builds = verified(root, earlier)
    path = root / "capture"
    initial, end = read(path / "start.json"), read(path / "end.json")
    require(
        initial["builds"] == p.digest(root / "builds.json")
        and end["start"] == p.digest(path / "start.json")
        and len(end["hashes"]) == 6,
        "Incomplete observation",
    )
    coverage = {}
    host = set()
    count = 0
    for parent in prep.PARENTS:
        points = coverage[parent] = {}
        for arm in prep.ARMS:
            tag = parent + "-" + arm
            src = path / (tag + ".jsonl")
            require(end["hashes"][tag] == p.digest(src), "Mismatched captures")
            frames = builds["engines"][parent]["base"]["static"]["path_counts"]
            program = builds["engines"][parent][arm]["executable"]
            data = [json.loads(t) for t in src.read_bytes().splitlines()]
            for (name, case, score), row in zip(schedule(), data, strict=True):
                require(name == row["name"], "Schedule changed")
                host.add((*row["meta"]["isa"], row["meta"]["msvc"]))
                metrics = analyze(row, case, program, start["references"]["pcm"][name], score, arm, frames)
                if metrics is not None:
                    points[name] = metrics
                count += 1
        require(set(points) == {"repeat0", "repeat127"}, "Missing phase")
    require(count == 60 and len(host) == 1, "Missing captures or processor change")
    return {
        "id": prep.NAME,
        "inputs": start,
        "builds": builds,
        "start": initial,
        "end": end,
        "fields": list(prep.FIELD),
        "host": list(next(iter(host))),
        "runs": count,
        "coverage": coverage,
        "advance": {s: all(m["later/post1"]["majority"] for m in d.values()) for s, d in coverage.items()},
    }


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("action", choices=("build", "check", "run", "verify"))
    a.add_argument("root", type=Path)
    a.add_argument("--reference", type=Path, default=p.ROOT / "artifacts/architecture/frame12/b1")
    a.add_argument("--parallel", type=int, choices=(1, 2, 3), default=2)
    args = a.parse_args()
    d = args.root.resolve()
    if args.action == "build":
        prepare(d, args.reference, args.parallel)
    if args.action in ("check", "build"):
        verified(d, args.reference)
        print(p.digest(d / "builds.json"))
    else:
        if args.action == "run":
            run(d, args.reference, args.parallel)
        summary = report(d, args.reference)
        target = d / "summary.json"
        if args.action == "run":
            p.write_new(target, summary)
        require(read(target) == summary, "Summary changed")
        print(p.digest(target), summary["advance"])
