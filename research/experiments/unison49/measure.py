"""Apply the frozen R48e probe to a collection of development RE renders."""

import argparse
import csv
import io
import json
from pathlib import Path

import numpy as np

from research.experiments.strike48 import listen as l
from research.experiments.sustain48 import probe

h, p, require = l.h, l.p, l.require
REF_SHA = "1dedb8085904083379cc845cf3fff8d5b52b157a8a01c52f4e66497d89f1295b"


def reference():
    table = probe.OUT / "metrics.csv"
    require(p.digest(table) == REF_SHA, "Recheck R48e")
    with table.open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def collect(folder, baseline, names):
    seen = set()
    for row in l.sources(folder):
        if row["style"] != "RE":
            continue
        key = l.name(row)
        parent = baseline[key]
        require(
            key not in seen
            and all(row[a] == parent[a] for a in ("id", "pedal", "keys", "real", "midi", "velocities")),
            "Changed input",
        )
        seen.add(key)
        perf, _, _ = h.performance(row)
        signal = np.load(folder / (row["id"] + ".npy"), allow_pickle=False).astype(float)
        require(np.isfinite(signal).all(), "Nonfinite RE")
        starts = np.array([q[0] for q in perf.notes]) + row["offsets_ms"][1] / 1000
        panel = ("S1" if perf.pressed else "S0") if key in names else "omit"
        for d in probe.measure(signal, 48000, starts, perf.notes[0][2]):
            yield dict(id=key, panel=panel, source=folder.name, **d)
    require(set(baseline) == seen, "Incomplete RE")


def report(rows, targets):
    table = {(x["id"], x["source"], x["kind"], int(x["strike"])): x for x in rows}
    require(len(table) == len(rows), "Repeated measurement")
    ref = [r for r in rows if r["source"] == "real" and r["kind"] == "peak" and int(r["strike"]) == 1]
    require(len(ref) == 28, "Different panel")
    result = {}
    for panel in ("S1", "S0", "matched"):
        keys = [r["id"] for r in ref if r["panel"] == ("S1" if panel == "matched" else panel)]
        if panel == "matched":
            keys = [
                k
                for k in keys
                if 2
                <= int(table[k, "real", "peak", 1]["order"])
                == int(table[k, "control", "peak", 1]["order"])
                <= 4
            ]
        require(len(keys) == (5 if panel == "matched" else 12), "Changed stratum")

        def arr(label, fld="ripple", mode="peak", keys=keys):
            return np.array([[float(table[k, label, mode, i][fld]) for i in (1, 2, 3)] for k in keys])

        def err(label, fld="ripple", mode="peak"):
            return np.abs(arr(label, fld, mode) - arr("real", fld, mode)).mean(1)

        def med(a):
            return round(float(np.median(a)), 6)

        baseline = err("control")
        for name in ["real", *targets]:
            delta = err(name)
            first = arr(name, "order")[:, 0]
            ref_ord = arr("control", "order")[:, 0]
            score = {
                "n": len(keys),
                "peak": med(delta),
                "wins": int(sum(delta < baseline)),
                "ties": int(sum(delta == baseline)),
                "mean_change": round(float((delta - baseline).mean()), 6),
                "band": med(err(name, mode="band")),
                "short": med(err(name, mode="short")),
                "swap": int(sum(first != ref_ord)),
                "side": int(sum(arr(name, "side_db")[:, 0] >= -10)),
                "peak_rel": med(err(name, "peak_rel")),
                "early": med(err(name, "early")),
                "mid": med(err(name, "mid")),
                "late": med(np.abs(arr(name, "late")[:, 0] - arr("real", "late")[:, 0])),
                "swing": [med(d) for d in arr(name).T],
                "rise": med(arr(name, "rise")[:, 0]),
                "per_record": dict(zip(keys, delta.round(7).tolist(), strict=True)),
            }
            result.setdefault(panel, {})[name] = score
            print(
                panel,
                name,
                *(score[k] for k in ("peak", "wins", "ties", "side", "swap", "band", "short", "late")),
            )
    return result


def save(path, content):
    if not path.exists():
        with path.open("xb") as f:
            f.write(content)
    require(path.read_bytes() == content, "Changed table")


def run(root, targets):
    require(
        targets[0] == "control"
        and not {"real", "synth"}.intersection(targets)
        and len(set(targets)) == len(targets),
        "Wrong labels",
    )
    baseline, names = l.split(l.sources(probe.ROOT))
    ref = reference()
    measures = []
    meta = {
        "R48e": REF_SHA,
        "source": {Path(f).name: p.digest(f) for f in (__file__, l.__file__, probe.__file__, h.__file__)},
        "runs": {},
    }
    for name in targets:
        folder = root / name
        data = list(collect(folder, baseline, names))
        if name == "control":
            rows = [r for r in ref if r["source"] == "synth"]
            require(
                all(
                    all(str(r[k]) == v for k, v in a.items() if k != "source")
                    for a, r in zip(rows, data, strict=True)
                ),
                "Control disagrees with R48e",
            )
        measures.extend(data)
        meta["runs"][name] = p.digest(folder / "done.json")

    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=measures[0].keys())
    writer.writeheader()
    writer.writerows(measures)
    save(root / "beats.csv", output.getvalue().encode("utf8"))
    result = report([r for r in ref if r["source"] == "real"] + measures, targets)
    result["provenance"] = meta | {"beats": p.digest(root / "beats.csv")}
    save(root / "beats.json", (json.dumps(result, sort_keys=True, allow_nan=False, indent=2) + "\n").encode())
    print(p.digest(root / "beats.json"))


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("root", type=Path)
    args.add_argument("labels", nargs="+")
    opts = args.parse_args()
    run(opts.root, opts.labels)
