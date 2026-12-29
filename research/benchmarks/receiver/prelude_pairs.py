"""A10h. Recount matched deadline crossings, without running or adjusting the timer."""

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

import numpy as np
import prelude
import prelude_report as trial
from prelude import ledger, require

ARCHIVE = prelude.ROOT / "research/measurements/architecture/a10h-prelude.json"


def tally(x, y, frequency, rate, size):
    """Fields are per input and callback index over four matched repetitions."""
    require(
        x.shape == y.shape and x.shape[0] == 4 and x.shape[-1] == 3 and x.ndim == 3,
        "Four complete timing passes required",
    )
    require(np.array_equal(x[..., 2], y[..., 2]), "Events changed")
    require(np.all(x[..., :2] > 0) and np.all(y[..., :2] > 0), "Invalid clocks")
    a = x[..., 0] * rate > frequency * size
    b = y[..., 0] * rate > frequency * size
    new = b & ~a
    lost = a & ~b

    def count(v):
        return int(v.sum())

    def describe(newer):
        events = newer & (x[..., 2] > 0)
        return {
            "n": count(newer),
            "event": count(events),
            "plain": count(newer) - count(events),
            "by_index": np.bincount(newer.sum(axis=0), minlength=5).tolist(),
        }

    def ratio(mask):
        return (y[mask, :2].astype(float) / x[mask, :2] - 1) * 100

    return {
        "calls": a.size,
        "both": count(a & b),
        "neither": count(~a & ~b),
        "left": describe(lost),
        "right": describe(new),
        "all_delta": np.array([count(b[i]) - count(a[i]) for i in range(4)]),
        "left_delta": ratio(lost),
        "right_delta": ratio(new),
        "indices": (new.astype(int) - lost).sum(axis=0),
    }


def summarize(rows):
    def combined(k):
        return sum(r[k] for r in rows)

    result = {k: combined(k) for k in ("calls", "both", "neither")}
    for side in ("left", "right"):
        r = result[side] = {k: sum(z[side][k] for z in rows) for k in ("n", "event", "plain")}
        count = np.sum([z[side]["by_index"] for z in rows], axis=0)
        require(
            int(count @ np.arange(5)) == r["n"] and int(count.sum() * 4) == result["calls"], "Bad index count"
        )
        r["repetitions"] = count.tolist()
        delta = np.concatenate([z[side + "_delta"] for z in rows])
        r["median_percent"] = np.median(delta, axis=0).round(6).tolist() if delta.size else None
        r["longer_but_fewer_cycles"] = (
            int((delta[:, 1] < 0).sum()) if side == "right" else int((delta[:, 1] > 0).sum())
        )
    require(
        result["calls"] == result["both"] + result["neither"] + result["left"]["n"] + result["right"]["n"],
        "Accounting mismatch",
    )
    net = np.concatenate([r["indices"] for r in rows])
    result["net_by_index"] = np.bincount(net + 4, minlength=9).tolist()
    result["change_by_round"] = combined("all_delta").tolist()
    result["misses"] = [result["both"] + result[side]["n"] for side in ("left", "right")]
    return result


def audit(root, stage):
    require(__debug__, "Assertions required")
    original = json.loads(ARCHIVE.read_bytes())
    require(
        original["method"] == ledger.digest(trial.__file__)
        and original["formal"]["evidence"] == trial.evidence(stage, "formal"),
        "Changed capture",
    )
    lock, cases = prelude.audit(root, stage)
    require(lock == original["lock"], "Changed lock")
    random.Random(prelude.SEED).shuffle(cases)
    data = {v: defaultdict(list) for _, v in trial.PAIRS}
    with (stage / "A10/formal/raw.jsonl").open(encoding="utf8") as f:
        for i, spec in enumerate(cases):
            d, _, _ = trial.decode(f, spec, i, 4)
            for ref, v in trial.PAIRS:
                r = tally(d[ref], d[v], original["formal"]["hz"], spec["hz"], spec["n"])
                for k in ("all", spec["case"], f"{spec['hz']}-{spec['width']}-{spec['n']}"):
                    data[v][k].append(r)
        require(next(f, None) is None, "Unexpected trailing records")
    result = {k: {s: summarize(rows) for s, rows in v.items()} for k, v in data.items()}
    for variant, values in result.items():
        require(
            values["all"]["misses"] == original["comparisons"][variant]["misses"]
            and values["all"]["calls"] * 4 == original["formal"]["callbacks"],
            "Missed call",
        )
    require(original["formal"]["evidence"] == trial.evidence(stage, "formal"), "Changed capture")
    return {
        "id": "A10h-recount",
        "records": ledger.digest(ARCHIVE),
        "script": ledger.digest(__file__),
        "comparisons": result,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "stage", "output"):
        p.add_argument(arg, type=Path)
    a = p.parse_args()
    result = audit(a.root, a.stage)
    ledger.write_new(a.output, result)
    for name, entry in result["comparisons"].items():
        print(name, entry["all"])
