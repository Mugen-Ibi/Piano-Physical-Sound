"""R33a. Freeze identical notes in two low-frequency windows of the R26 reports."""
import argparse
from collections import defaultdict
import json
import math
from pathlib import Path

from research import compare
from research.experiments import structure_metrics as r26
from research.framework import provenance as ledger
from research.reproduce import canonical

PLAN = ledger.ROOT/"docs/rd07/frame-plan.md"
ORIGINAL = ledger.ROOT/"research/measurements/rd07/r26.json"
WINDOWS = [[0, 100], [110, 260]]
BAND = [40, 160]
METRICS = ("A", "B", "decay")


def label(row):
    if row["instrument"] == "MAPS":
        return "MAPS-wet" if row["pedal"] else "MAPS-dry"
    return row["instrument"]


def levels(record):
    return [record["bands"][i][-1] for i in (0, 1)]


def screen(real, noise, flags):
    if len(real) != 2 or not all(map(math.isfinite, real)):
        raise ValueError("Invalid reference levels")
    if noise is not None and not math.isfinite(noise):
        raise ValueError("Invalid background level")
    a, b = [noise is not None and x >= -55 and x >= noise+10 for x in real]
    unflagged = not flags
    return dict(all=True, no_noise=noise is None, flagged=bool(flags), only_A=a and not b and unflagged,
                only_B=b and not a and unflagged, A=a and unflagged, B=b and unflagged,
                both=a and b and unflagged, ignoring_flags=a and b)


def error(actual, predicted):
    if len(actual) != 2 or len(predicted) != 2 or not all(map(math.isfinite, [*actual, *predicted])):
        raise ValueError("Expected two observed and two simulated levels")
    a, b = (y-x for x, y in zip(actual, predicted, strict=True))
    return dict(A=a, B=b, decay=b-a)


def stats(rows, control, trial, draws=compare.field_compare.DRAW_COUNT):
    pairs = []
    for r in rows:
        a = error(r["real"], r["model"][control])
        b = error(r["real"], r["model"][trial])
        pairs.append((r["key"], r["velocity"], {k: [a[k], b[k]] for k in METRICS}))
    return compare.field_compare.describe(pairs, METRICS, draws)


def support(rows):
    return dict(notes=len(rows), keys=len({r["key"] for r in rows}))


def assemble(rows, comparisons):
    result = {}
    groups = defaultdict(list)
    for row in rows:
        groups[row["group"]].append(row)
    for group, subset in groups.items():
        sets = {k: [r for r in subset if r["mask"][k]] for k in subset[0]["mask"]}
        common = sets["both"]
        ranges = dict(lower=(57, 70), middle=(71, 83), upper=(84, 108))
        dynamics = dict(soft=(1, 45), medium=(46, 89), loud=(90, 127))
        strata = {k: support([r for r in common if a <= r[axis] <= b]) for axis, breaks in
                  (("key", ranges), ("velocity", dynamics)) for k, (a, b) in breaks.items()}
        changes = {f"{a}-{b}": {mask: stats(sets[mask], a, b) for mask in ("both", "ignoring_flags")}
                   for a, b in comparisons}
        result[group] = dict(counts={k: support(v) for k, v in sets.items()}, strata=strata, changes=changes,
                             selected=canonical(sorted(r["source"] for r in common)))
    return result


def observations(split, frozen):
    if split not in ("dev", "check"):
        raise ValueError("Only pre-existing R26 data")
    used = {}

    def load(tail):
        path = r26.FOLDER/f"low{tail}.json"
        key = path.relative_to(ledger.ROOT).as_posix()
        digest = ledger.digest(path)
        compare.check(digest == frozen["inputs"][key], f"Modified R26 inputs {key}")
        used[key] = digest
        data = json.loads(path.read_bytes())
        compare.check(data["bands"][-1] == BAND and data["windows"][:2] == WINDOWS and
                      data["split"] == split, "Wrong low-frequency report")
        return data

    reports = {"base": load(f"-{split}treble22")}
    for name in r26.LOCKED:
        reports[name] = load(f"{split}26{name}")
    rows = []
    for cases in zip(*(r["rows"] for r in reports.values()), strict=True):
        base = cases[0]
        for row in cases:
            compare.same(base, row, ("key", "velocity", "source", "instrument", "pedal", "real"))
            compare.check(base["times"][0] == row["times"][0] and 57 <= row["key"] <= 108, "Wrong onset")
        noise = base["real"]["noise"]
        noise = None if noise is None else noise[-1]
        measured = levels(base["real"])
        rows.append(dict(group=label(base), key=base["key"], velocity=base["velocity"],
                         source=base["source"], onset=base["times"][0], pedal=base["pedal"],
                         noise=noise, real=measured, flags=base["flags"], mask=screen(measured, noise, base["flags"]),
                         model={n: levels(r["model"]) for n, r in zip(reports, cases, strict=True)},
                         onset_change_ms={n: round(1000*(r["times"][1]-base["times"][1]), 6)
                                          for n, r in zip(reports, cases, strict=True)}))
    compare.check(len(rows) == len({r["source"] for r in rows}), "Duplicate take in R26")
    comparisons = [("base", name) for name in r26.LOCKED] + [("even", "flash"), ("even", "bottom")]
    return dict(inputs=used, observations=rows, groups=assemble(rows, comparisons))


def analysis():
    frozen = json.loads(ORIGINAL.read_bytes())
    stages = {s: observations(s, frozen) for s in ("dev", "check")}
    dev, check = ({r["source"] for r in stages[s]["observations"]} for s in ("dev", "check"))
    compare.check(not dev & check, "Same take in both splits")
    return dict(schema=1, experiment="R33a", plan=ledger.digest(PLAN), original=ledger.digest(ORIGINAL),
                source=ledger.digest(__file__), metrics=ledger.digest(compare.field_compare.__file__),
                draws=compare.field_compare.DRAW_COUNT, seed=compare.field_compare.SEED, stages=stages)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    data = analysis()
    ledger.write_new(args.output, data)
    for split, stage in data["stages"].items():
        for group, item in stage["groups"].items():
            m = item["changes"]["base-even"]["both"].get("decay")
            print(split, group, item["counts"]["both"], m and (m["mean"], m["mae"], m["ci95"]))
