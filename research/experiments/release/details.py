"""Derived medians used in README. Reads local numerical output only."""

import json
import numpy as np
import sys

sys.path.insert(0, ".")
from research.experiments.release import common

d = common.destination(sys.argv)
rows = json.loads((d / "rows.json").read_text())
sources = ["real", "r32", "old"]
out = {}


def stats(name, items):
    out[name] = [len(items), *np.round(np.median(items, axis=0), 4).tolist()]


for sty in ("NO", "ST", "RE"):
    t = [
        a
        for a in rows
        if a["style"] == sty
        and not a["ped"]
        and a["key"] < 89
        and a["real"]["tail800_all"] - a["real"]["bg_all"] >= 10
    ]
    for src in sources:
        stats(
            sty + "_" + src,
            [
                [
                    a[src]["tail800_width"],
                    a[src]["tail800_width"] - a[src]["attack_width"],
                    a[src]["tail800_all"] - a[src]["tail400_all"],
                ]
                for a in t
            ],
        )
hi = [a for a in rows if a["style"] == "NO" and a["key"] >= 72]
pairs = [
    (a, b)
    for a in hi
    for b in hi
    if a["key"] == b["key"] and a["ped"] == b["ped"] and a["dyn"] == "P" and b["dyn"] == "F"
]
controls = json.loads((d / "controls.json").read_text())
for src in sources:
    attack = {a[0]: a[2] for a in controls[src]["contrast"]}
    for key in ("peak", "earlyPeak", "earlyPeak_raw"):
        stats(
            src + "_" + key,
            [[a[src][key] - b[src][key], a[src][key] - b[src][key] + attack[a["key"]]] for a, b in pairs],
        )
        for dyn in ("P", "M", "F"):
            delta = [a[src][key] - a["real"][key] for a in hi if a["dyn"] == dyn]
            out[src + "_" + key + "_" + dyn] = [
                len(delta),
                round(float(np.median(delta)), 4),
                sum(t > 0 for t in delta),
            ]
    for k in ("peakTime", "earlyTime", "earlyTime_raw"):
        out[src + "_" + k + "_90"] = sum(a[src][k] == 90 for a in hi)
    out[src + "_low"] = sum(t[4] <= 310 for t in controls[src]["scores"])
(d / "details.json").write_text(json.dumps(out, indent=1), encoding="utf8")
