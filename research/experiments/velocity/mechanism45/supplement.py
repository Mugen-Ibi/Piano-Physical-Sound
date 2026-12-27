"""Secondary diagnostics using only the R45a control and curve traces."""
import json
import sys

import numpy as np

from .analyze import GROUPS, KEYS, analyze, arrivals, db, directory, digest, level, power, read, require, write_new

BANDS = {**GROUPS, "76-80": range(76, 81), "81-87": range(81, 88), "88-108": range(88, 109)}
PATHS = ("wire", "mechanism", "omit_near", "omit_rail", "omit_box")


def attack_body(y, start=0):
    require(0 <= start <= len(y) - 9600, "incomplete body window")
    a = db(power(y[start:start+960]))
    b = db(power(y[start+960:start+9600]))
    return np.array([a, b, a-b])


def mixed(control, curve):
    def stems(rec):
        a = (rec["trace"][:, 2:10] * np.float32(.70)).astype(float)
        return a[:, :2], a[:, 2:].reshape(-1, 3, 2).sum(axis=1)
    sw, sm = stems(control)
    tw, tm = stems(curve)
    # Change one weak path at a time. Strong inputs are bit-identical.
    def width_change_term(y):
        require(np.abs(y).max() < .68, "nonlinear mixed path")
        return -attack_body(y)
    start, end = width_change_term(sw + sm), width_change_term(tw + tm)
    wire, mech = width_change_term(tw + sm), width_change_term(sw + tm)
    w = .5 * ((wire-start) + (end-mech))
    m = .5 * ((mech-start) + (end-wire))
    require(np.max(np.abs(w + m - (end-start))) < 1e-10, "allocation")
    actual = attack_body(control["out"].astype(float)) - attack_body(curve["out"].astype(float))
    require(np.max(np.abs(w + m - actual)) < .002, "mix differs from original change")
    return {f"{metric}.change.{name}": float(val)
            for name, values in (("wire", w), ("mechanism", m), ("interaction", end-wire-mech+start))
            for metric, val in zip(("attack", "body", "relative"), values, strict=True)}


def inspect(root):
    summary, rows = analyze(root)
    require(json.loads((root / "summary.json").read_bytes()) == summary, "primary summary mismatch")
    require(json.loads((root / "rows.json").read_bytes()) == rows, "primary rows mismatch")
    data = {name: read(root / name) for name in ("control", "curve")}
    lookup = {(r["model"], r["key"], r["command"]): r for r in rows}
    require(len(lookup) == len(rows) == 352, "duplicate, missing or extra records")
    keys = {}
    for k in KEYS:
        stats = mixed(data["control"][k-21, 0], data["curve"][k-21, 0])
        for model in data:
            pair = [lookup[model, k, v] for v in (12, 111)]
            weak, strong = pair
            fixed, shifted = [], []
            for j, r in enumerate(pair):
                x = data[model][k-21, j]["out"].astype(float)
                require(arrivals(x) == r["samples"]["full"], "inconsistent timing")
                fixed.append(attack_body(x))
                shifted.append(attack_body(x, r["samples"]["full"]["t12"]))
                require(r["force"]["first"] == r["samples"]["wire"]["first"], "contact vs wire")
                prefix = f"{model}.{r['command']}."
                for path in ("force", "full", "wire", "mechanism"):
                    timing = r["force"] if path == "force" else r["samples"][path]
                    stats[prefix + path + ".first"] = timing["first"]
                    stats[prefix + path + ".ms"] = timing["t12"] / 48
                stats[prefix + "speed"] = r["speed"]
                for window in ("attack", "body", "0-2", "2-5", "5-10", "10-20"):
                    w = r["windows"][window]
                    p = prefix + window + "."
                    stats[p + "interference"] = w["wire_interference"]
                    stats[p + "all_cross"] = w["total_interference"]
                    stats[p + "mechanism_wire"] = w["level"]["mechanism"] - w["level"]["wire"]
                    for path in PATHS:
                        stats[p + "full_minus_" + path] = w["level"]["full"] - w["level"][path]
            for index, metric in enumerate(("attack", "body", "relative")):
                def width(path):
                    return level(strong, path, metric) - level(weak, path, metric)
                p = f"{model}.{metric}."
                stats[p + "width"] = width("full")
                stats[p + "shift"] = float((shifted[1]-shifted[0] - (fixed[1]-fixed[0]))[index])
                for path in PATHS:
                    stats[p + "width_minus_" + path] = width("full") - width(path)
        keys[str(k)] = stats
    return keys


def describe(keys):
    for name, group in BANDS.items():
        print(name)
        for metric in ("attack", "relative"):
            for template in ("control.{}.width", "control.{}.width_minus_wire",
                             "control.{}.width_minus_omit_near", "control.{}.width_minus_omit_rail",
                             "control.{}.width_minus_omit_box", "{}.change.wire", "{}.change.mechanism",
                             "{}.change.interaction", "control.{}.shift"):
                column = template.format(metric)
                a = np.array([keys[str(k)][column] for k in group])
                print(column, "min/median/max", *(round(float(t), 4) for t in (min(a), np.median(a), max(a))))


if __name__ == "__main__":
    folder = directory(sys.argv[1])
    values = inspect(folder)
    path = folder / "supplement.json"
    payload = {"script": digest(__file__), "source": digest(folder / "rows.json"), "keys": values}
    if path.exists():
        require(json.loads(path.read_bytes()) == payload, "supplement changed")
    else:
        write_new(path, payload)
    print(path.name, digest(path))
    describe(values)
