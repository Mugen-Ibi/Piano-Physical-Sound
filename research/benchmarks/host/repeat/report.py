"""R41j. Locate divergence without selecting or aligning a peak window."""

import argparse
import itertools
import json
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.benchmarks.host import differences

from . import cases, play

ledger, require = play.ledger, play.require
LIMITS = (1e-4, 1e-3, 1e-2, 1e-1)


def segment(left, right):
    require(left.shape == right.shape and len(left) and left.shape[1] == 2, "Stereo shape")
    require(np.isfinite(left).all() and np.isfinite(right).all(), "Nonfinite audio")
    x = left.astype("f8")
    y = right.astype("f8")
    squares = differences.energy(x, y)
    delta = np.abs(x - y)
    i, j = map(int, np.unravel_index(delta.argmax(), delta.shape))
    trace = delta.max(axis=1)
    crossed = [int(np.argmax(trace > t)) if trace[i] > t else None for t in LIMITS]
    return {
        "frames": len(left),
        "squares": squares,
        "db": differences.ratio_db(squares[2], sum(squares[:2]) / 2),
        "peak": float(delta[i, j]),
        "at": [i, j],
        "values": [float(x[i, j]), float(y[i, j])],
        "first_over": crossed,
    }


def row(c, win, linux):
    require(len(win) == len(linux) == len(list(c.calls())), "Call count")
    ranges = []
    start = 0
    for name, frames, _ in c.segments():
        ranges.append((name, start, start + frames))
        start += frames
    changed = []
    for i, (w, u) in enumerate(zip(win, linux, strict=True)):
        require(w[0] == u[0] and len(w[2]) == len(u[2]), "Mismatched frames")
        if w[1] != u[1]:
            changed.append(i)
    x, y = [np.frombuffer(b"".join(v[2] for v in data), "<f4").reshape(-1, 2) for data in (win, linux)]
    require(len(x) == len(y) == start, "Duration")
    metrics = segment(x, y)
    epochs = []
    for label, lo, hi in ranges:
        epochs.append({"name": label, "start": lo, **segment(x[lo:hi], y[lo:hi])})
    require(max(e["peak"] for e in epochs) == metrics["peak"], "Wrong window peak")
    for i in range(len(LIMITS)):
        hits = [e["start"] + e["first_over"][i] for e in epochs if e["first_over"][i] is not None]
        require((min(hits) if hits else None) == metrics["first_over"][i], "Wrong threshold crossing")
    require(
        np.allclose(np.sum([e["squares"] for e in epochs], axis=0), metrics["squares"], atol=0, rtol=1e-12),
        "Inconsistent total",
    )
    return {
        "width": c.width,
        "group": c.group,
        "keys": list(c.keys),
        "interval": c.interval,
        "sustain": c.sustain,
        "shift": c.shift,
        "changed_state": changed,
        "calls": len(win),
        "all": metrics,
        "segments": epochs,
    }


def summarize(rows):
    require(rows, "Empty cohort")
    champion = max(rows, key=lambda r: r["all"]["peak"])
    selected = max(champion["segments"], key=lambda r: r["peak"])
    totals = np.sum([r["all"]["squares"] for r in rows], axis=0).tolist()
    ratios = [r["all"]["db"] for r in rows if r["all"]["db"] is not None]
    return {
        "count": len(rows),
        "squares": totals,
        "db": differences.ratio_db(totals[2], sum(totals[:2]) / 2),
        "median_db": float(np.median(ratios)) if ratios else None,
        "max_db": max(ratios, default=None),
        "changed_state": sum(len(r["changed_state"]) for r in rows),
        "state_calls": sum(r["calls"] for r in rows),
        "over": [sum(r["all"]["peak"] > x for r in rows) for x in LIMITS],
        "peak": {
            "keys": champion["keys"],
            "window": selected["name"],
            "start": selected["start"],
            **champion["all"],
        },
        "largest": [
            {"keys": r["keys"], "peak": r["all"]["peak"], "db": r["all"]["db"]}
            for r in sorted(rows, key=lambda r: -r["all"]["peak"])[:5]
        ],
    }


def analyze(prior, folder):
    evidence = {k: play.verify(prior, folder, k) for k in play.DIGESTS}
    require(len({v["files"]["control.bin"] for v in evidence.values()}) == 1, "Stimulus mismatch")
    rows = []
    with ExitStack() as stack:
        readers = []
        for k in ("win", "linux"):
            _, trace = play.source(prior, k)
            stream = stack.enter_context((folder / k / "captures.bin").open("rb"))
            readers.append(cases.capture(stream, cases.sentinels(trace)))
        for a, b in zip(*readers, strict=True):
            require(a[0] == b[0], "Different contexts")
            rows.append(row(a[0], a[1], b[1]))
    require(len(rows) == 558, "Partial cases")
    results = {}

    def key(r):
        return (r["width"], r["group"], r["interval"])

    for (w, k, gap), part in itertools.groupby(sorted(rows, key=key), key=key):
        members = list(part)
        group = summarize(members)
        if k in ("full", "closed", "plain", "no_shift"):
            group["phases"] = {
                seg["name"]: seg for seg in members[0]["segments"] if seg["name"].startswith("tail")
            }
            group["attack"] = (
                members[0]["segments"][group["peak"]["at"][0] // 257]
                if group["peak"]["at"][0] < 257 * 127
                else None
            )
        if k == "band":
            group["bands"] = {str(r["keys"][0]): r["all"] for r in members}
        results[f"{w}/{k}/{gap}"] = group
    raw = b"".join(
        (json.dumps(r, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode() for r in rows
    )
    data = {
        "id": "R41j",
        "source": play.PARENT,
        "inputs": evidence,
        "scripts": play.scripts(),
        "compare": ledger.digest(__file__),
        "metrics": ledger.digest(differences.__file__),
        "numpy": np.__version__,
        "levels": list(LIMITS),
        "cases": len(rows),
        "rows": sha256(raw).hexdigest(),
        "groups": results,
        "hosts": {k: play.load(folder / k / "start.json")["system"] for k in play.DIGESTS},
    }
    return data, raw


def main(prior, folder, output, verify):
    summary, detail = analyze(prior, folder)
    rows = output / "cases.jsonl"
    report = output / "summary.json"
    if verify:
        require(ledger.digest(rows) == summary["rows"] and play.load(report) == summary, "Saved result changed")
    else:
        output.mkdir(parents=True)
        with rows.open("xb") as f:
            f.write(detail)
        ledger.write_new(report, summary)
    print(summary["rows"], ledger.digest(report))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prior", type=Path)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    main(args.prior, args.folder, args.output, args.verify)
