"""R38l. Separate waveform proof and append-only, explicitly exclusive clock capture."""

import argparse
import io
import json
import struct
import subprocess
from pathlib import Path

import plan
from plan import capacity, ledger, read, require, signature, stats

SIZES = {0: 34740}
TOOL = Path(__file__).resolve()
FORMAT = "<QQ"
TRACES = ("order.json", "runs.jsonl", "samples.bin")


def internal(blob, width):
    data = memoryview(blob)
    cursor = 0

    def take(n):
        nonlocal cursor
        chunk = data[cursor : cursor + n]
        require(len(chunk) == n, "Partial internal trace")
        cursor += n
        return chunk

    magic, lanes, copies, repeats, key_size, bank_size, rate, compiler, hz = struct.unpack("<9I", take(36))
    require(
        (magic, lanes, copies, repeats, rate) == (0x38334C52, 4 if width == "sse2" else 8, 32, 64, 96000),
        "Internal protocol mismatch",
    )
    require(compiler > 0 and hz > 0 and bank_size >= 88 * key_size > 0, "Missing layout or timer")
    observations = {}
    batches = {}
    for key in plan.KEYS:
        age = struct.unpack("<I", take(4))[0]
        check = take(80 * 6)
        records = list(struct.iter_unpack("<20I", check))
        require(1 < age <= rate // 20 and all(r[0] == key and r[4] > 0 for r in records), "Key or retirement")
        require([bool(r[3]) for r in records] == [True, True, False, False, False, True], "Unexpected contact")
        observations[str(key)] = {
            "age": age,
            "strings": records[0][1],
            "groups": records[0][2],
            "evidence": signature(check),
        }
        times = list(struct.iter_unpack(FORMAT, take(16 * repeats * 6)))
        batches[key] = {name: times[j::6] for j, name in enumerate(plan.MOMENTS)}
    empty = list(struct.iter_unpack(FORMAT, take(16 * 512)))
    require(cursor == len(data), "Extra internal data")
    meta = {
        "width": width,
        "msvc": compiler,
        "hz": hz,
        "key_bytes": key_size,
        "bank_bytes": bank_size,
        "copies": copies,
        "repeats": repeats,
        "observations": observations,
    }
    return meta, batches, empty


def task(root, job, trace):
    _, width, rate, nkeys, name = job
    if not rate:
        binary = plan.exe(root, name, "key_" + width)
        blob = subprocess.check_output([binary], timeout=90)
        state = internal(blob, width)[0]
        require(len(blob) == SIZES[0], "Internal length")
        trace.write(blob)
        return state, {}
    c = plan.case(rate, nkeys)
    data = capacity.encode(c, plan.events(c))
    meta, times, stereo = capacity.execute(plan.exe(root, name, "capacity"), width, c, data, trace)
    require(
        len(times) == c.blocks and 0 < meta["peak"] <= 0.991 and meta["playback"] == [0, 0, 0],
        "Playback failure",
    )
    meta.pop("empty")
    mark = {
        "msvc": meta["msvc"],
        "hz": meta["hz"],
        "width": meta["backend"],
        "input": signature(data),
        "output": signature(stereo),
        "peak": meta["peak"],
        "frames": c.frames,
    }
    return mark, meta


def label(job):
    return "-".join(map(str, job[1:]))


def identity(root):
    return {
        "version": "R38l",
        "engine": plan.verified(root),
        "recorder": ledger.digest(TOOL),
        "seed": plan.SEED,
        "timing": ledger.digest(TOOL.with_name("report.py")),
    }


def check_marks(marks):
    methods = {(s["msvc"], s["hz"]) for s in marks.values()}
    require(len(methods) == 1 and len(marks) == 84, "Timing and compiler identities")
    for i, (width, rate, keys) in enumerate(plan.WORKLOADS):
        comparisons = {n: marks[label((i, width, rate, keys, n))] for n in plan.MODELS}
        if rate:
            require(len({r["input"] for r in comparisons.values()}) == 1, "Different inputs")
        else:
            require(all(r["width"] == width for r in comparisons.values()), "Different key width")
        for before, after in plan.PAIRS:
            a, b = comparisons[before], comparisons[after]
            if rate:
                require(a == b, f"Different PCM or setup {before}, {after}, {width}, {rate}, {keys}")
            else:
                require(a["observations"] == b["observations"], f"Key discrepancy {before}, {after}, {width}")


def proof(root):
    path = root / "signals"
    path.mkdir()
    inputs = identity(root)
    ledger.write_new(path / "start.json", {"identity": inputs, "time": ledger.timestamp()})
    marks = {}
    for number, job in enumerate(plan.schedule()[:84], 1):
        mark, _ = task(root, job, io.BytesIO())
        marks[label(job)] = mark
        if number % 6 == 0:
            print(number, 84, flush=True)
    ledger.write_new(path / "observed.json", marks)
    check_marks(marks)
    require(inputs == identity(root), "Binaries or method changed during verification")
    ledger.write_new(
        path / "passed.json",
        {
            "time": ledger.timestamp(),
            "files": {n: ledger.digest(path / n) for n in ("start.json", "observed.json")},
        },
    )


def verified(root):
    path = root / "signals"
    done = read(path / "passed.json")
    require(
        done["files"] == {n: ledger.digest(path / n) for n in ("start.json", "observed.json")}, "Proof changed"
    )
    inputs = identity(root)
    require(inputs == read(path / "start.json")["identity"], "Stale input or runner")
    marks = read(path / "observed.json")
    check_marks(marks)
    return {"identity": inputs, "signals": ledger.digest(path / "passed.json")}, marks


def record(root, out):
    baseline, marks = verified(root)
    order = plan.schedule()
    out.mkdir()
    ledger.write_new(
        out / "order.json",
        {"provenance": baseline, "jobs": order, "system": ledger.environment(), "started": ledger.timestamp()},
    )
    with (
        (out / "samples.bin").open("xb") as raw,
        (out / "runs.jsonl").open("x", encoding="utf8", newline="\n") as log,
    ):
        for index, job in enumerate(order):
            start = raw.tell()
            row = {"job": job, "start": start, "time": ledger.timestamp()}
            seen, meta = task(root, job, raw)
            raw.flush()
            row.update(meta=meta, invariant=seen, size=raw.tell() - start)
            print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=log, flush=True)
            require(marks[label(job)] == seen, "Render changed")
            if (index + 1) % len(plan.MODELS) == 0:
                print(ledger.timestamp(), index + 1, len(order), flush=True)
    require((baseline, marks) == verified(root), "Input changed")
    ledger.write_new(
        out / "done.json",
        {"files": {n: ledger.digest(out / n) for n in TRACES}, "finished": ledger.timestamp()},
    )


def playback(path, jobs, marks):
    """No clock invocation. Reconstruct per-launch measurements, retaining the initial callback."""
    with (path / "samples.bin").open("rb") as raw, (path / "runs.jsonl").open("r", encoding="utf8") as log:
        for entry, job in zip(log, jobs, strict=True):
            record = json.loads(entry)
            mark, meta = record["invariant"], record["meta"]
            require(
                record["job"] == job and raw.tell() == record["start"] and mark == marks[label(job)],
                "Trace order, offset or control changed",
            )
            tour, width, rate, keys, name = job
            data = raw.read(record["size"])
            require(len(data) == record["size"], "Abbreviated call records")
            if not rate:
                found, ticks, empty = internal(data, width)
                require(not meta and mark == found, "Different internal output")
            else:
                c = plan.case(rate, keys)
                require(
                    (c.blocks + stats.EMPTY) * 16 == len(data)
                    and mark["frames"] == c.frames
                    and meta["playback"] == [0, 0, 0]
                    and meta["backend"] == width
                    and all(meta[k] == mark[k] for k in ("msvc", "hz", "peak")),
                    "Corrupt capacity sample",
                )
                values = list(struct.iter_unpack(FORMAT, data))
                ticks, empty = values[: c.blocks], values[c.blocks :]
            yield (tour, width, rate, keys, name), mark, meta, ticks, empty
        require(not raw.read(1), "Extra measurements")


def replay(root, out):
    done = read(out / "done.json")
    require(done["files"] == {n: ledger.digest(out / n) for n in TRACES}, "Archived timing changed")
    baseline, marks = verified(root)
    guide = read(out / "order.json")
    jobs = plan.schedule()
    require(guide["provenance"] == baseline and guide["jobs"] == jobs, "Incorrect plan")
    return guide, done, marks, playback(out, jobs, marks)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("proof", "check", "record", "replay", "verify"))
    p.add_argument("name")
    p.add_argument("--trial", default="first")
    p.add_argument("--exclusive", action="store_true")
    a = p.parse_args()
    parent = ledger.location(a.name, plan.WORK)
    target = ledger.location(a.trial, parent)
    if a.action == "record":
        if not a.exclusive:
            p.error("Dedicated slot required")
        record(parent, target)
    elif a.action == "proof":
        proof(parent)
    elif a.action == "check":
        print(verified(parent)[0]["signals"])
    else:
        import report

        result = report.analyze(*replay(parent, target))
        destination = target / "report.json"
        if a.action == "replay":
            ledger.write_new(destination, result)
        else:
            require(result == read(destination), "Summary changed")
        print(destination, ledger.digest(destination))
