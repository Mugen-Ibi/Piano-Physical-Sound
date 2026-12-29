"""R41h. Compare two ABI-1 captures of the same inputs without alignment or gain fitting."""

from __future__ import annotations

import argparse
import itertools
import json
import math
import struct
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.benchmarks.host import signals
from research.framework import provenance as ledger

require = signals.require
PARENT = "343395634626770e59993156249754617a36f763"
PLAN = ledger.ROOT / "docs/rd07/abi-platform-plan.md"
SOURCES = {
    "win": "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c",
    "linux": "7467b2636609b0c655da97ee6bc070ef3ec62d3be6e301e5b8c2552320a1c135",
}
FIELDS = (
    "size",
    "sample_rate",
    "backend",
    "held_keys",
    "latched_keys",
    "sustain",
    "rail",
    "sostenuto",
    "soft",
    "reserved",
    "frames",
    "events",
)
WINDOW = np.hanning(1024)
HOP = len(WINDOW) // 2
SIGNALS = ("stereo", "sum", "difference", "spectrum")


def ratio_db(err, ref):
    if ref > 0 and err > 0:
        return 10 * (math.log10(err) - math.log10(ref))
    return None


def spectral(a):
    # Keep both channels. sqrt(2) scales the interior positive bins to count both signs.
    x = np.lib.stride_tricks.sliding_window_view(a, len(WINDOW), axis=0)[::HOP]
    magnitude = np.abs(np.fft.rfft(x * WINDOW, axis=-1))
    magnitude[..., 1:-1] *= math.sqrt(2)
    return magnitude


def energy(x, y):
    return [float((s * s).sum(dtype=np.float64)) for s in (x, y, y - x)]


def measure(x, y, with_spectrum):
    require(x.shape == y.shape and x.shape[1] == 2 and len(x) > 0, "Unequal or empty stereo")
    require(x.dtype == y.dtype == np.dtype("<f4"), "Expected little-endian binary32")
    require(np.isfinite(x).all() and np.isfinite(y).all(), "Nonfinite stereo")
    raw = x.view("<u4") != y.view("<u4")
    numeric = int(np.count_nonzero(x != y))
    words = int(np.count_nonzero(raw))
    first = None
    if words:
        pos = np.unravel_index(int(raw.argmax()), raw.shape)
        first = [*map(int, pos), *(f"{s.view('<u4')[pos]:08x}" for s in (x, y))]
    a, b = x.astype("f8"), y.astype("f8")
    data = {
        "stereo": energy(a, b),
        "sum": energy(a[:, 0] + a[:, 1], b[:, 0] + b[:, 1]),
        "difference": energy(a[:, 0] - a[:, 1], b[:, 0] - b[:, 1]),
    }
    windows = 0
    if with_spectrum:
        require(len(a) >= len(WINDOW), "Incomplete spectral window")
        windows = 1 + (len(a) - len(WINDOW)) // HOP
        data["spectrum"] = energy(spectral(a), spectral(b))
    return {
        "frames": len(x),
        "changed_frames": int(raw.any(axis=1).sum()),
        "words": words,
        "numeric": numeric,
        "signed_zeros": words - numeric,
        "first": first,
        "peak": float(np.abs(b - a).max()),
        "windows": windows,
        "squares": data,
    }


def exact_call(left, right):
    require(left[:4] == right[:4], "Input mismatch")
    a, b = left[4], right[4]
    for raw in a, b:
        require(all(math.isfinite(f) for f in struct.unpack_from("<4f", raw, 20)), "Nonfinite status")
    changes = [
        f for f, m, n in zip(FIELDS, signals.STATE.unpack(a), signals.STATE.unpack(b), strict=True) if m != n
    ]
    return changes, left[5] != right[5]


def history(suite, case, pairs):
    statuses = Counter()
    audio = [bytearray(), bytearray()]
    calls = status_changes = output_changes = 0
    first_state = None
    for left, right in pairs:
        fields, changed = exact_call(left, right)
        if fields and first_state is None:
            first_state = [calls, fields]
        statuses.update(fields)
        status_changes += bool(fields)
        output_changes += changed
        for buf, entry in zip(audio, (left, right), strict=True):
            buf.extend(entry[5])
        calls += 1
    data = measure(*(np.frombuffer(buf, "<f4").reshape(-1, 2) for buf in audio), with_spectrum=suite != 1)
    return {
        "suite": suite,
        "case": list(case),
        "group": signals.category(suite, case),
        "calls": calls,
        "state": status_changes,
        "fields": dict(statuses),
        "first_state": first_state,
        "outputs": output_changes,
        **data,
    }


def distribution(values):
    if not values:
        return {"count": 0}
    return {
        "count": len(values),
        "min": min(values),
        "median": float(np.median(values)),
        "p95": sorted(values)[math.ceil(len(values) * 0.95) - 1],
        "max": max(values),
    }


def summarize(rows):
    totals = {
        k: sum(r[k] for r in rows)
        for k in (
            "calls",
            "state",
            "outputs",
            "frames",
            "changed_frames",
            "words",
            "numeric",
            "signed_zeros",
            "windows",
        )
    }
    result = {
        "histories": len(rows),
        **totals,
        "changed_histories": sum(bool(r["words"]) for r in rows),
        "fields": dict(sum((Counter(r["fields"]) for r in rows), Counter())),
        "peak": distribution([r["peak"] for r in rows]),
        "peak_case": max(rows, key=lambda r: r["peak"])["case"] if totals["numeric"] else None,
        "first": next(([r["case"], r["first"]] for r in rows if r["words"]), None),
    }
    for k in SIGNALS:
        if k == "spectrum" and not totals["windows"]:
            continue
        powers = [r["squares"][k] for r in rows]
        a, b, d = (math.fsum(col) for col in zip(*powers, strict=True))
        by_history = [ratio_db(e, (x + y) / 2) for x, y, e in powers]
        data = {
            "squares": [a, b, d],
            "ratio_db": ratio_db(d, (a + b) / 2),
            "per_history_db": distribution([v for v in by_history if v is not None]),
            "zero_reference": sum(x + y == 0 for x, y, _ in powers),
            "zero_delta": sum(e == 0 for _, _, e in powers),
        }
        if k != "spectrum":
            data["rms_delta"] = math.sqrt(d / (totals["frames"] * (2 if k == "stereo" else 1)))
        result[k] = data
    return result


def source(folder, pair, suite):
    # Authenticate the prior dataset, including the original comparator and generator.
    record = folder / (pair + "1") / "run"
    proof = record / "summary.json"
    require(ledger.digest(proof) == SOURCES[pair], "Wrong prior report")
    saved = json.loads(proof.read_bytes())
    require(saved["id"] == "R41d" and saved["source"] == PARENT, "Wrong engine")
    require(saved["start"]["inputs"]["host"]["source"] == signals.sources(), "Changed ABI fixture")
    data = []
    suite_rows = saved["comparisons"][signals.NAMES[suite]]
    for arm in "base", "repeat":
        filename = f"{suite}-{arm}.bin"
        raw = (record / filename).read_bytes()
        require(
            sha256(raw).hexdigest() == saved["end"]["files"][filename] == suite_rows[arm]["sha256"],
            "Recording digest mismatch",
        )
        data.append(raw)
    require(data[0] == data[1], "Self comparison changed")
    return data[0], suite_rows["base"]


def compare(folder, suite):
    (win, w), (linux, u) = (source(folder, tag, suite) for tag in SOURCES)
    reference = signals.compare(suite, win, linux)
    for field in "histories", "input", "state", "stereo":
        require(reference[field] == u[field], "Changed reported input, state or output")
    require(w["input"] == u["input"], "Recorded inputs differ")
    pairs = zip(signals.entries(win, suite), signals.entries(linux, suite), strict=True)
    rows = []
    for case, chunk in itertools.groupby(pairs, key=lambda p: p[0][0]):
        rows.append(history(suite, case, chunk))
    require(len(rows) == w["histories"] == u["histories"], "History count")
    groups = {}
    for key, counters in reference["groups"].items():
        info = summarize([row for row in rows if row["group"] == key])
        for var in ("calls", "frames", "state", "outputs"):
            require(info[var] == counters["output" if var == "outputs" else var], "ABI counter mismatch")
        groups[key] = info
    return rows, {"all": summarize(rows), "groups": groups, "checks": reference["first_difference"]}


def build(folder):
    metrics, data = {}, []
    for suite in (1, 2, 3):
        records, group = compare(folder, suite)
        metrics[signals.NAMES[suite]] = group
        data.extend(records)
    raw = b"".join(
        (json.dumps(row, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
        for row in data
    )
    summary = {
        "id": "R41h",
        "source": PARENT,
        "inputs": SOURCES,
        "plan": ledger.digest(PLAN),
        "python": ledger.digest(__file__),
        "abi": signals.sources(),
        "numpy": np.__version__,
        "rows": sha256(raw).hexdigest(),
        "count": len(data),
        "results": metrics,
    }
    return raw, summary


def run(folder, out, verify):
    raw, summary = build(folder)
    records, report = out / "rows.jsonl", out / "summary.json"
    if verify:
        require(records.read_bytes() == raw and json.loads(report.read_bytes()) == summary, "Results changed")
    else:
        out.mkdir(parents=True)
        with records.open("xb") as f:
            f.write(raw)
        ledger.write_new(report, summary)
    print(summary["rows"], ledger.digest(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.out, args.verify)
