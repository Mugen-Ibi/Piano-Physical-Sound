"""Aggregate played contacts and independently check the local extrema with Decimal."""

from __future__ import annotations

import argparse
import json
import math
import struct
from decimal import Decimal, localcontext
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from research.benchmarks.attack.power import reference

from . import collect

require, ledger, signals = collect.require, collect.ledger, collect.signals
REASONS = ("inactive", "threshold", "stalled", "bracket", "truncated")
LIMITS = (0.00002, 0.001, 0.1, 1.0)


@lru_cache(maxsize=16384)
def precise(words):
    with localcontext() as ctx:
        ctx.prec = 72
        values = struct.unpack("<8f", struct.pack("<8I", *words))
        require(all(map(math.isfinite, values)), "Invalid stored value")
        *args, f = map(Decimal.from_float, values)
        require(
            0 <= f <= 950 and args[2] > 0 and args[3] > 0 and args[4] > 0 and args[5] > 1 and args[6] >= 0,
            "Parameters",
        )
        residual = min(reference.equation(args, f)[0], Decimal(950) - f)
        if args[0] + args[1] <= 0:
            result = Decimal(0)
        else:
            result = reference.root(args, f)
        error = abs(result - f)
        require(error <= abs(residual) + Decimal("1e-35"), "Non-monotone result")
        return float(result), float(abs(residual)), float(error)


def read_extreme(tokens, reason, total, kind):
    require(len(tokens) == 15, "Missing peak")
    magnitude, solution = map(float, tokens[:2])
    stage, index, iterations, stalls, *v = map(int, tokens[2:])
    require(0 <= stage < len(total) and 0 <= index < 88 * total[stage] and 21 <= v[-1] <= 108, "Peak address")
    require(
        stalls == int(reason == 2)
        and 0 <= iterations <= 7
        and (iterations == 0) == (reason == 0)
        and (reason != 4 or iterations == 7),
        "Peak stop",
    )
    root, residual, error = precise(tuple(v[:-1]))
    verified = residual if kind == "residual" else error
    # Twice the double iteration's absolute bound, with extra room for pow and arithmetic.
    require(
        math.isclose(solution, root, rel_tol=1e-12, abs_tol=5e-12)
        and math.isclose(magnitude, verified, rel_tol=3e-12, abs_tol=5e-10),
        "Precision cross-check",
    )
    return {
        "call": stage,
        "row": index,
        "iterations": iterations,
        "key": v[-1],
        "words": [f"{w:08x}" for w in v[:-1]],
        "observed": magnitude,
        "double_root": solution,
        "decimal_root": root,
        "decimal_residual": residual,
        "decimal_error": error,
    }


def read_group(tokens, frames):
    require(len(tokens) == 52, "Row length")
    case, reason, count, cap, positive, seven, *values = map(int, tokens[:22])
    require(0 <= reason < len(REASONS) and 0 <= cap <= positive <= count and count > 0, "Group keys")
    iterations, residuals, errors = values[:8], values[8:12], values[12:16]
    require(
        sum(iterations) == count
        and min(iterations) >= 0
        and iterations[-1] == seven
        and iterations[0] == (count if reason == 0 else 0)
        and (reason != 4 or seven == count),
        "Group stop",
    )
    row = {
        "id": case,
        "reason": REASONS[reason],
        "count": count,
        "positive": positive,
        "limit": cap,
        "seven": seven,
        "iterations": iterations,
    }
    for kind, values, offset in (("residual", residuals, 22), ("error", errors, 37)):
        peak = read_extreme(tokens[offset : offset + 15], reason, frames, kind)
        require(count >= values[0] >= values[1] >= values[2] >= values[3] >= 0, "Unordered counts")
        require(
            all((v > 0) == (peak["observed"] > x) for v, x in zip(values, LIMITS, strict=True)),
            "Peak/count mismatch",
        )
        require(iterations[peak["iterations"]] > 0, "Unknown peak iteration")
        row[kind] = {"exceeded": values, "worst": peak}
    return row


def rows(suite, path):
    entries = [row.split() for row in path.read_text(encoding="ascii").splitlines()]
    pos = 0
    result = []
    for idx, (case, frames) in enumerate(signals.schedule(suite)):
        require(pos < len(entries), "Missing history")
        head = list(map(int, entries[pos]))
        require(
            len(head) == 5 and head[:4] == [idx, -1, len(frames), 88 * sum(frames)] and 0 < head[4] <= head[3],
            "Coverage",
        )
        pos += 1
        covered = 0
        last = -1
        while pos < len(entries) and len(entries[pos]) == 52:
            row = read_group(entries[pos], frames)
            k = REASONS.index(row["reason"])
            require(row["id"] == idx and k > last, "Group order")
            covered += row["count"]
            result.append({**row, "suite": suite, "case": list(case)})
            last = k
            pos += 1
        require(covered == head[-1], "Missing contact record")
    require(pos == len(entries), "Trailing row")
    return result


def tally(samples):
    out = {k: sum(r[k] for r in samples) for k in ("count", "positive", "limit", "seven")}
    out["iterations"] = [sum(r["iterations"][i] for r in samples) for i in range(8)]
    out["histories"] = len({r["id"] for r in samples})
    for kind in ("residual", "error"):
        counts = [sum(r[kind]["exceeded"][i] for r in samples) for i in range(len(LIMITS))]
        top = None
        if samples:
            case = max(samples, key=lambda r: r[kind]["worst"]["observed"])
            top = {**case[kind]["worst"], "id": case["id"], "case": case["case"], "reason": case["reason"]}
        out[kind] = {"exceeded": counts, "worst": top}
    return out


def summary(samples):
    totals = tally(samples)
    require(totals["count"] > 0 and totals["positive"] > 0, "No contact in suite")
    return {
        "all": totals,
        "iterations_only": tally([r for r in samples if r["reason"] != "inactive"]),
        "reasons": {k: tally([r for r in samples if r["reason"] == k]) for k in REASONS},
        "by_width_rate": {
            f"{width}/{hz}": tally([r for r in samples if r["case"][:2] == [width, hz]])
            for width in signals.WIDTHS
            for hz in signals.RATES
        },
    }


def report(folder, original, output, verify):
    manifest = collect.verify(folder, original)
    tables = {}
    all_rows = []
    for suite in collect.SUITES:
        data = rows(suite, folder / "run" / str(suite) / "played.txt")
        tables[signals.NAMES[suite]] = summary(data)
        all_rows.extend(data)
    raw = "".join(
        json.dumps(r, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n" for r in all_rows
    ).encode()
    info = {
        "id": "R41i",
        "manifest": manifest,
        "source": collect.ENGINE,
        "tools": collect.resources(),
        "started": collect.load(folder / "run/start.json"),
        "finished": collect.load(folder / "run/done.json")["finished"],
        "build": collect.identity(folder),
        "script": ledger.digest(__file__),
        "reference": ledger.digest(reference.__file__),
        "rows": sha256(raw).hexdigest(),
        "groups": len(all_rows),
        "extrema_checked": 2 * len(all_rows),
        "levels": list(LIMITS),
        "results": tables,
    }
    path = output / "summary.json"
    if verify:
        require(
            (output / "cases.jsonl").read_bytes() == raw and collect.load(path) == info, "Recomputation changed"
        )
    else:
        output.mkdir(parents=True)
        with (output / "cases.jsonl").open("xb") as f:
            f.write(raw)
        ledger.write_new(path, info)
    print(info["extrema_checked"], info["rows"], ledger.digest(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report(args.folder, args.original, args.output, args.verify)
