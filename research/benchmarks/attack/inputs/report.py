"""Audit all four crossings, paired solver outputs and interventions using the saved streams."""

import argparse
import json
from zipfile import ZipFile

import numpy as np
import trial

ledger, old, require = trial.ledger, trial.old, trial.require
HOSTS = trial.HOSTS
ARCHIVE = trial.ROOT / "research/measurements/rd07/first-step-edges.zip"
EXPECTED = "f1e97bd38e506220767167f053172a924d898c3440c42c72e060d2e9fcb57ce4"
COLUMNS = ("free", "initial", "compliance", "dt", "stiffness", "power", "hysteresis")
RATES = (44100, 48000, 88200, 96000)
COUNTS = ("no_contact", "single", "seven", "stalls", "at_limit", "zero")


def first(mask):
    return int(np.argmax(mask)) if mask.any() else None


def bits(x):
    return [f"{v:08x}" for v in x]


def distribution(values):
    if len(values) == 0:
        return {"n": 0}
    return {
        "n": len(values),
        **dict(
            zip(
                ("p50", "p95", "p99", "p999", "max"),
                np.percentile(values, [50, 95, 99, 99.9, 100]).tolist(),
                strict=True,
            )
        ),
    }


def grouped(mask):
    n = len(mask)
    return {
        "total": int(mask.sum()),
        "first": first(mask),
        "rate": mask.reshape(4, n // 4).sum(axis=1).tolist(),
        "branch": mask.reshape(n // 16, 16).sum(axis=0).tolist(),
    }


def load(root, host, action, g, width):
    path = root / host / action / f"{g}-{width}.bin"
    return np.memmap(path, mode="r", dtype="<u4", shape=(trial.N, trial.CATEGORIES[action] // 4))


def input_delta(a, b):
    output = {}
    for i, field in enumerate(COLUMNS):
        av, bv = a[:, i], b[:, i]
        mask = av != bv
        item = output[field] = grouped(mask)
        if item["total"]:
            j = item["first"]
            item["example"] = bits([av[j], bv[j]])
            item["abs"] = distribution(
                np.abs(av[mask].view("<f4").astype(float) - bv[mask].view("<f4").astype(float))
            )
    output["any"] = grouped(np.any(a != b, axis=1))
    return output


def counts(samples):
    force, plain, it, stall = samples[:, :4].T
    require(np.array_equal(force, plain) and (it <= 7).all() and (stall <= 1).all(), "Unexpected contact")
    v = force.view("<f4")
    require(np.isfinite(v).all() and v.min() >= 0 and v.max() <= 950, "Bad force")
    out = [(it == 0).sum(), (it == 1).sum(), (it == 7).sum(), stall.sum(), (v == 950).sum(), (v == 0).sum()]
    return dict(zip(COUNTS, map(int, out), strict=True))


def witness(contact, other, a, b, index):
    if index is None:
        return None

    def detail(x, row):
        return {
            "input": bits(x[index]),
            "force": bits(row[index, :1])[0],
            "iterations": int(row[index, 2]),
            "stalls": int(row[index, 3]),
            "arguments": bits(row[index, 4:11]),
            "returns": bits(row[index, 11:]),
        }

    return {"index": index, "left": detail(contact, a), "right": detail(other, b)}


def differences(left, right, x, y):
    observed = left[:, :4] != right[:, :4]
    force = observed[:, 0]
    change = observed.any(axis=1)
    absolute = np.abs(left[:, 0].view("<f4").astype(float) - right[:, 0].view("<f4").astype(float))
    return {
        "force_bits": grouped(force),
        "iterations": grouped(observed[:, 2]),
        "stalls": grouped(observed[:, 3]),
        "any": grouped(change),
        "nonzero_abs": int(np.count_nonzero(absolute)),
        "absolute_N": distribution(absolute),
        "changed_N": distribution(absolute[force]),
        "first": witness(x, y, left, right, first(change)),
        "worst": witness(x, y, left, right, int(np.argmax(absolute)) if force.any() else None),
    }


def power(left, right, x):
    n = len(x)
    same = np.ones(n, dtype=bool)
    changed = (left[:, :4] != right[:, :4]).any(axis=1)
    stages = []
    for i in range(7):
        pair = (left[:, 2] > i) & (right[:, 2] > i)
        calls = (left[:, 2] > i) | (right[:, 2] > i)
        reached = same & calls
        common = reached & pair & (left[:, 4 + i] == right[:, 4 + i])
        uneven = reached & ~common
        mismatch = common & (left[:, 11 + i] != right[:, 11 + i])
        same &= ~(mismatch | uneven)
        stages.append(
            {
                "step": i + 1,
                "comparable": int(common.sum()),
                "first_different": grouped(mismatch),
                "before_return_difference": grouped(uneven),
                "changed_result": int((changed & mismatch).sum()),
                "witness": witness(x, x, left, right, first(mismatch)),
            }
        )
    return {
        "stages": stages,
        "unchanged_calls_different_result": grouped(changed & same),
        "changed_calls_same_result": grouped(~changed & ~same),
    }


def intervention(records, foreign):
    status = records[:, 0]
    require((status < 16).all(), "Unknown intervention status")
    bad = records[:, 1] != foreign[:, 2]
    output = (records[:, 2:] != foreign[:, :4]).any(axis=1)
    require(
        np.array_equal(bad, (status & 4) != 0) and np.array_equal(output, (status & 8) != 0), "Flag mismatch"
    )
    return {
        "failed": grouped(status != 0),
        "extra": int(((status & 1) != 0).sum()),
        "argument": int(((status & 2) != 0).sum()),
        "iterations": int(bad.sum()),
        "result": int(output.sum()),
    }


def diff(a, b):
    return {k: b[k] - a[k] for k in COUNTS}


def crossing(root, w, known):
    # First coordinate is the generator, second is the solver.
    inputs = {g: load(root, g, "generate", g, w) for g in HOSTS}
    output = {(g, h): load(root, h, "solve", g, w) for g in HOSTS for h in HOSTS}
    totals = {g + "-" + h: counts(t) for (g, h), t in output.items()}
    for g in HOSTS:
        values = inputs[g].view("<f4")
        require(np.isfinite(values).all() and (values[:, 2:] > 0).all(), "Invalid input")
        for i, hz in enumerate(RATES):
            require((values.reshape(4, -1, 7)[i, :, 3] == np.float32(1 / hz)).all(), "Rate block mismatch")
        require(totals[g + "-" + g] == {k: known[g][k] for k in COUNTS}, "Diagonal differs from R41c")
    a, b = HOSTS
    aa, ab, ba, bb = [totals[g + "-" + h] for g, h in ((a, a), (a, b), (b, a), (b, b))]
    summary = {
        "totals": totals,
        "native": diff(aa, bb),
        "generator_win": diff(aa, ba),
        "generator_linux": diff(ab, bb),
        "solver_win": diff(aa, ab),
        "solver_linux": diff(ba, bb),
        "interaction": diff(diff(aa, ba), diff(ab, bb)),
    }
    methods = {"diagonal": differences(output[a, a], output[b, b], inputs[a], inputs[b])}
    powers = {}
    feeds = {}
    for g in HOSTS:
        x = inputs[g]
        methods["solver_" + g] = differences(output[g, a], output[g, b], x, x)
        methods["generator_" + g] = differences(output[a, g], output[b, g], inputs[a], inputs[b])
        powers[g] = power(output[g, a], output[g, b], x)
        for h, other in ((a, b), (b, a)):
            feed = load(root, h, "feed", g, w)
            feeds[g + "-" + h] = intervention(feed, output[g, other])
    require(diff(summary["solver_win"], summary["solver_linux"]) == summary["interaction"], "Bad interaction")
    return {
        "inputs": input_delta(inputs[a], inputs[b]),
        "summary": summary,
        "matched": methods,
        "powers": powers,
        "feed": feeds,
    }


def audit(root):
    require(ledger.digest(ARCHIVE) == EXPECTED, "Different historical trials")
    history = {}
    with ZipFile(ARCHIVE) as z:
        for h, tag in zip(HOSTS, ("trial2", "linux1"), strict=True):
            tables = json.loads(z.read(tag + "/rows.json"))
            require(tables["sse2"] == tables["avx2"], "Historical widths differ")
            history[h] = next(
                row for row in tables["sse2"] if row["group"] == "original" and row["mxcsr"] == "1f80"
            )
    origins = {}
    logs = {}
    same_widths = {}
    for h in HOSTS:
        origins[h] = trial.origin(root, h)
        logs[h] = {}
        for act in trial.CATEGORIES:
            stage = trial.record(root, act, h)
            begin = trial.read(root / h / act / "start.json")
            require(begin == {k: stage[k] for k in ("origin", "time")}, "Begin stamp")
            logs[h][act] = stage
            for g in HOSTS if act != "generate" else (h,):
                hashes = {stage["entries"][g + "-" + w]["output"] for w in old.WIDTHS}
                same_widths[f"{g}-{h}-{act}"] = len(hashes) == 1
    require(origins["win"]["generated"] == origins["linux"]["generated"], "Different solver programs")
    measures = {width: crossing(root, width, history) for width in old.WIDTHS}
    if all(same_widths.values()):
        require(measures["sse2"] == measures["avx2"], "Inconsistent width statistics")
    return {
        "id": "R41f",
        "history": EXPECTED,
        "origins": origins,
        "logs": logs,
        "equal_streams": same_widths,
        "rates": list(RATES),
        "measurements": measures,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    root = trial.name(args.folder)
    data = audit(root)
    path = root / "report.json"
    if not args.verify:
        ledger.write_new(path, data)
    require(trial.read(path) == data, "Changed analysis")
    print(ledger.digest(path), sum(data["equal_streams"].values()), "matching streams")
    for w, row in data["measurements"].items():
        print(
            w,
            row["inputs"]["any"]["total"],
            "input changes",
            {k: v["any"]["total"] for k, v in row["matched"].items()},
            {k: v["failed"]["total"] for k, v in row["feed"].items()},
        )
