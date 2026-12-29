"""R32 descriptive comparisons. No model fitting. See the predeclared protocol."""
import argparse
from collections import defaultdict
from dataclasses import asdict
import json
from pathlib import Path
from statistics import fmean, median
import sys

from research.framework import provenance
from research.experiments.trim import VARIANTS, REV, edits

sys.path.insert(0, str(provenance.ROOT/"research/tools"))
import field_compare as field

LOCAL = {91, 92, 104, 105}
REGIONS = {"low": (21, 47), "mid": (48, 78), "high": (79, 108)}


def read(root, name, split):
    folder = root/f"R32-field-{split}-{name}"
    end = provenance.verify(folder)
    start = json.loads((folder/"start.json").read_bytes())
    run = json.loads((folder/end["output"]).read_bytes())
    settings = start["settings"]
    variant = settings["variant"]
    if (variant["source"]["commit"] != REV or variant["changes"] != list(map(asdict, edits(name))) or
            run["engine"] != start["binary"]["sha256"] or run["split"] != split or
            settings["method"] != "memory" or settings["study"] != "field" or
            settings["metric"] != provenance.digest(provenance.ROOT/"research/tools"/"field_study.py")):
        raise ValueError(f"Changed design {folder}")
    return run, dict(variant=variant["patch_sha256"], engine=run["engine"], metric=settings["metric"],
                     output=end["output_sha256"], trace=provenance.digest(folder/"finish.json"),
                     rows=len(run["rows"]), seconds=end["wall_seconds"])


def paired(base, other, local=False):
    if base.get("render") != other.get("render"):
        raise ValueError("Confounded render settings")
    field.descriptors(base, other)
    a, b = field.index(base), field.index(other)
    for unit in sorted(a):
        if local and unit[1] not in LOCAL and a[unit] != b[unit]:
            raise ValueError(f"Smooth changed an unaffected note {unit}")
    return {k: (a[k], b[k]) for k in sorted(a)}


def metric(pairs):
    if not pairs:
        return None
    a, b = zip(*pairs, strict=True)
    start = fmean(map(abs, a))
    end = fmean(map(abs, b))
    return dict(n=len(pairs), base=start, treatment=end, change=end - start,
                better=sum(abs(y) < abs(x) for x, y in pairs),
                worse=sum(abs(y) > abs(x) for x, y in pairs),
                max_change=max(abs(y) - abs(x) for x, y in pairs))


def levels(pair, field_name="level", gain=0.):
    return tuple(x["delta"][field_name] - gain for x in pair)


def neighbor(all_notes, local):
    changes = []
    for k, v in sorted(all_notes):
        adjacent = [(j, v) for j in range(k-1, k+2)]
        if local and not LOCAL.intersection((k-1, k, k+1)):
            continue
        if all(t in all_notes for t in adjacent):
            prev, cur, nxt = (levels(all_notes[t]) for t in adjacent)
            changes.append(tuple(c - (p + n)/2 for p, c, n in zip(prev, cur, nxt, strict=True)))
    return metric(changes)


def span(subset):
    dynamic = defaultdict(dict)
    for (k, v), pair in subset.items():
        dynamic[k][v] = levels(pair)
    diffs = []
    for by_velocity in dynamic.values():
        if len(by_velocity) >= 2:
            diffs.append(tuple(b-a for a, b in zip(by_velocity[min(by_velocity)], by_velocity[max(by_velocity)],
                                                  strict=True)))
    return metric(diffs)


def describe(notes, gain):
    fields = ("mean_erb_mae", "late", "end", "attack", "body_high", "band_mae", "width_mae")
    return dict(n=len(notes), keys=len({k for k, _ in notes}),
                level=metric([levels(r, gain=gain) for r in notes.values()]),
                span=span(notes), **{f: metric([levels(r, f) for r in notes.values()]) for f in fields})


def analyze(pairs, local=False):
    by_piano = defaultdict(dict)
    for (piano, key, velocity), pair in pairs.items():
        by_piano[piano][key, velocity] = pair
    result = {}
    for piano, notes in sorted(by_piano.items()):
        gain = median(levels(r)[0] for r in notes.values())
        kept = {x: r for x, r in notes.items() if not local or x[0] in LOCAL}
        regions = {name: describe({x: r for x, r in notes.items() if lo <= x[0] <= hi}, gain)
                   for name, (lo, hi) in REGIONS.items()}
        result[piano] = dict(gain=gain, full=describe(notes, gain), affected=describe(kept, gain),
                             neighbor=neighbor(notes, local), regions=regions,
                             changed=sum(a["synth"] != b["synth"] for a, b in notes.values()))
    return result


def comparison(root, splits, names):
    results, provenance_records = {}, {}
    controls = {}
    for split in splits:
        controls[split], provenance_records[split+"-base"] = read(root, "base", split)
    for name in names:
        pairs = {}
        for split in splits:
            treatment, provenance_records[split+"-"+name] = read(root, name, split)
            new = paired(controls[split], treatment, name == "smooth")
            if set(new).intersection(pairs):
                raise ValueError("Duplicate split units")
            pairs.update(new)
        results[name] = analyze(pairs, name == "smooth")
    return dict(schema=1, protocol=provenance.digest(provenance.ROOT/"docs/rd07/trim-plan.md"),
                comparator=provenance.digest(__file__), base=REV, runs=provenance_records, results=results)


def selected(result):
    by_name = result["results"]
    def score(name):
        return fmean(s["full"]["level"]["change"] for s in by_name[name].values())
    return min(("simple", "log"), key=score)


def report(root, phase):
    if phase == "development":
        result = comparison(root, ["dev"], VARIANTS[1:])
        result["selected"] = selected(result)
        return result
    dev = comparison(root, ["dev"], VARIANTS[1:])
    name = selected(dev)
    if phase == "validation":
        return comparison(root, ["check", "b1"], (name, "smooth"))
    return comparison(root, ["dev", "check", "b1"], (name, "smooth"))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("phase", choices=["development", "validation", "combined"])
    p.add_argument("output", type=Path)
    p.add_argument("--root", type=Path, default=provenance.RUNS)
    a = p.parse_args()
    data = report(a.root, a.phase)
    provenance.write_new(a.output, data)
    for name, by_piano in data["results"].items():
        for piano, changes in by_piano.items():
            sample = changes["affected"]
            values = [sample[x] for x in ("level", "mean_erb_mae", "late", "span")] + [changes["neighbor"]]
            print(name, piano, sample["n"], *("n/a" if x is None else f'{x["change"]:+.4f}' for x in values))
    if "selected" in data:
        print("Selected", data["selected"])
