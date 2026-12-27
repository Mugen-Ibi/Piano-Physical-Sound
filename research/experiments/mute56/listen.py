"""R56c-e. Matched dynamics plus a fixed final-strike window."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import anchored as a
from research.experiments.onset54 import matched

from . import model

MODES = {"c": ("D", 119), "d": ("B", 121), "e": ("C", 123)}


def groups():
    choices = matched.select()
    singles = []
    for pedal in (False, True):
        keys = [k for k, d in choices.items() if d["P"]["pedal"] == pedal]
        a.require(len(keys) == 8, "Paired set")
        singles.extend(choices[keys[i]] for i in (0, 3, 7))
    catalog, labels = a.l.split(a.h.panels()["r32"]["rows"])
    rows = [catalog[n] for n in labels if not catalog[n]["pedal"]]
    rows.sort(key=lambda r: (r["keys"][0], r["id"]))
    a.require(len(rows) == 12, "Repeated set")
    names = [rows[round(i * (len(rows) - 1) / 5)]["id"] for i in range(6)]
    return [("first", -0.04, [d[dyn]["id"] for d in singles]) for dyn in "PF"] + [("last", -0.25, names)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("test", choices=MODES)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    mode, index = MODES[args.test]
    a.pairs(
        args.root,
        args.out,
        args.seed if args.seed is not None else secrets.randbits(128),
        model.SUITE,
        "mute",
        mode,
        "R56" + args.test,
        index,
        groups(),
        (__file__, model.__file__, matched.__file__, Path(__file__).with_name("plan.md")),
    )
