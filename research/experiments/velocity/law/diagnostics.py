"""Cross-check R40c native thresholds with separately rendered ABI buffers."""

import csv
from collections import Counter
from itertools import product

import numpy as np

from research.framework import provenance as ledger
from research.reproduce import canonical

from . import models, steps, sweeps

PRIMARY = steps.PRIMARY
# Tests/dynamics.cpp emits ten significant digits. This allowance applies
# only to text serialization and different reductions, never a gate.
DISPLAY = 1.0e-8
PROBE = (84, 86, 87, 88, 90)


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read_launches(root):
    names = models.MODELS
    out = {}
    expected = set(product(range(21, 109), (100,), (0,), range(1, 128)))
    expected.update(product(PROBE, steps.DYNAMICS, (127,), range(1, 128)))
    for name in names:
        data = {}
        with (root / (name + ".csv")).open(newline="", encoding="ascii") as fp:
            for x in csv.DictReader(fp):
                key = tuple(int(x[k]) for k in ("key", "width", "soft", "velocity"))
                check(key not in data, "Repeated strike")
                y = tuple(float(x[k]) for k in ("mapped", "speed", "stiffness", "power", "tint"))
                check(
                    1 <= y[0] <= 127 and y[1] > 0 and y[2] > 0 and y[3] > 1 and -1 < y[4],
                    "Invalid initial condition",
                )
                data[key] = y
        check(set(data) == expected and np.isfinite(list(data.values())).all(), "Probe coverage")
        out[name] = data
    for k, w, s, v in expected:
        row = {name: out[name][k, w, s, v] for name in names}
        check(len({(x[0], x[3], x[4]) for x in row.values()}) == 1, "Mapping, power or tint moved")
        if not s:
            for n, others in models.UNSHIFTED.items():
                check(all(row[n] == row[o] for o in others), "Unshifted launch mismatch")
        else:
            # For these short treble wires the two speed-mediated felt
            # modifiers are zero. This equality need not hold below key 84.
            for a, b in (("command", "felt"), ("speed", "work")):
                check(row[a][1] == row[b][1], "Failed speed control")
            for a, b in (("command", "speed"), ("felt", "work")):
                check(row[a][2] == row[b][2], "Failed stiffness control")
    return out


def close(value, other):
    if not np.isclose(value, other, atol=DISPLAY, rtol=0.0):
        raise ValueError(f"ABI/static mismatch {value!s}, {other!s}")


def entries(keys, data):
    return [[int(keys[i]), int(j) + 2, float(data[i, j])] for i, j in np.argwhere(data < 0)]


def compare_steps(keys, data, native):
    check(tuple(keys) == sweeps.KEYS and data.shape == (88, 2, 127), "Incomplete unshifted grid")
    last = native[-1]
    attack, body = np.diff(data, axis=-1).transpose(1, 0, 2)
    early = last["attack_0_20_ms"]
    for delta, lower, upper in (
        (attack, early["min_step"], early["max_step"]),
        (body, last["min_velocity_step"], last["max_velocity_step"]),
    ):
        for value, record in ((delta.min(), lower), (delta.max(), upper)):
            close(value, record["db"])
            close(value, delta[record["key"] - 21, record["velocity"] - 2])
    jump = np.diff(data[:, 1, :], axis=0)
    peak = last["max_adjacent_key_jump"]
    close(abs(jump).max(), peak["db"])
    close(abs(jump[peak["key"] - 22, peak["velocity"] - 1]), peak["db"])
    for lo, hi in ((1, 127), (16, 120), (32, 116), (60, 100), (76, 116)):
        span = data[:, 1, hi - 1] - data[:, 1, lo - 1]
        printed = last[f"span_{lo}_{hi}_db"]
        for f in ("min", "max", "mean"):
            close(getattr(span, f)(), printed[f])
    check(np.count_nonzero(attack < 0) == early["inversions"], "Inconsistent onset")
    by_type = {
        "inversion": entries(keys, body),
        "jump": [[int(i) + 22, int(j) + 1, float(jump[i, j])] for i, j in np.argwhere(abs(jump) > 6)],
    }
    for tag, values in by_type.items():
        reports = [r[tag] for r in native[:-1] if tag in r]
        for (k, v, db), item in zip(values, reports, strict=True):
            check((k, v) == (item["key"], item["velocity"]), "Inconsistent exception")
            close(db, item["db"])


def flag_deltas(width, attack, body):
    """Partial endpoint checks. Full-board averages cannot be checked on a subset."""
    low, high = (0.05, 1.4) if width == 100 else (0.01, 2.2)
    return {
        "attack_nonpositive": int((attack <= 0).sum()),
        "body_small": int((body <= low).sum()),
        "body_large": int((body >= high).sum()),
    }


def view(keys, width, data):
    attack, body = np.diff(data, axis=-1).transpose(1, 0, 2)
    adjacent = np.diff(data[:, 1, :], axis=0)[np.diff(keys) == 1]
    flags = flag_deltas(width, attack, body)
    flags["adjacent_over"] = int((abs(adjacent) > 6).sum())
    # Never compare across gaps in the endpoint subset.
    return {
        "flags": flags,
        "adjacent_pairs": len(adjacent) * 127,
        "jump": float(abs(adjacent).max()) if adjacent.size else None,
        "attack": entries(keys, attack),
        "body": entries(keys, body),
        "attack_range": [float(attack.min()), float(attack.max())],
        "body_range": [float(body.min()), float(body.max())],
    }


def paired(reversals, keys, data, launches, width):
    result = []
    for key, v, _ in reversals:
        i = keys.index(key)
        row = {}
        for n in models.MODELS:
            first = launches[n][key, width, 127, v - 1]
            last = launches[n][key, width, 127, v]
            attack, body = data[n][i, :, v - 1] - data[n][i, :, v - 2]
            row[n] = [last[1] - first[1], last[2] - first[2], float(attack), float(body)]
        result.append({"width": width, "key": key, "v": v, "differences": row})
    return result


def summarize_sweep(phase, rows, native, launches):
    groups = {}
    for row in rows:
        key = row["soft"], row["width"], row["brightness"]
        groups.setdefault(key, []).append(row)
    output, pairs = [], []
    for (soft, width, bright), selected in sorted(groups.items()):
        keys = [r["key"] for r in selected]
        check(keys == sorted(set(keys)), "Unsorted keys")
        frames, result = {}, {}
        for n in models.MODELS:
            records = [r["results"][n] for r in selected]
            data = np.array([[r["attack"], r["body"]] for r in records])
            item = view(keys, width, data)
            item["pcm"] = canonical([r["pcm"] for r in records])
            item["peak"] = max(r["peak"] for r in records)
            frames[n], result[n] = data, item
            if phase == "unshifted":
                compare_steps(keys, data, native[PRIMARY, 0, width, n])
            if phase == "observed":
                orig = [
                    r["inversion"]
                    for r in native[PRIMARY, soft, width, n][:-1]
                    if "inversion" in r and r["inversion"]["key"] in keys
                ]
                for (k, v, delta), recorded in zip(item["body"], orig, strict=True):
                    check((recorded["key"], recorded["velocity"]) == (k, v), "Changed observed failure")
                    close(delta, recorded["db"])
        if phase == "observed":
            pairs.extend(paired(result["command"]["body"], keys, frames, launches, width))
        output.append({"soft": soft, "width": width, "brightness": bright, "keys": keys, "records": result})
    return {"groups": output, "pairs": pairs}


def describe(parent):
    folder = parent / "engines"
    native, sources, gate = {}, {}, {n: [] for n in models.MODELS}
    for phase in ("primary", "rates"):
        result, meta = steps.replay(folder, parent / phase, phase)
        native.update(result)
        sources[phase] = meta
        for setting, rows in result.items():
            if not rows[-1]["pass"]:
                gate[setting[-1]].append(list(setting[:3]))
    for name in models.MODELS:
        if any(r["nonpositive"] for r in sources["primary"]["binaries"][name]["launch"]["checks"]):
            gate[name].append("speed")
    launches = read_launches(parent / "primary")
    sweep = {}
    for phase in ("unshifted", "observed", "endpoints"):
        rows, end = sweeps.read(folder, phase, parent / phase)
        item = sweep[phase] = summarize_sweep(phase, rows, native, launches)
        item.update(output=end, renders=len(rows) * 127 * len(models.MODELS))
        if phase == "endpoints":
            for part in item["groups"]:
                for name, series in part["records"].items():
                    if any(series["flags"].values()):
                        gate[name].append([PRIMARY, part["soft"], part["width"], part["brightness"]])
    counts = Counter(key[-1] for key in native)
    data = {
        "id": "R40c",
        "method": ledger.digest(__file__),
        "sources": sources,
        "settings": dict(counts),
        "native": [{"setting": list(k), "rows": v} for k, v in native.items()],
        "sweeps": sweep,
        "flags": gate,
    }
    return data, launches
