"""Absolute distances for paired development notes from assess.py."""
import argparse
import csv
from pathlib import Path

import numpy as np

BANDS = ((41, 60), (61, 76), (77, 99), (100, 108))
METRICS = ("attack", "attack_erb_mae", "body_erb_mae", "mean_erb_mae", "tip", "energy",
           "air", "harm", "late", "end", "width_mae", "beat", "body_level")


def table(path):
    with path.open(encoding="utf8", newline="") as f:
        rows = list(csv.DictReader(f))
    d = {(r["source"], int(r["key"]), int(r["velocity"])): r for r in rows}
    if len(rows) != len(d):
        raise ValueError(f"Duplicate recording {path}")
    return d


def summary(models):
    base = models[0]
    for model in models:
        if set(base) != set(model):
            raise ValueError("Unpaired notes")
        for key in base:
            if base[key]["recording"] != model[key]["recording"]:
                raise ValueError("Changed recording")
            if key[1] < 41 and base[key]["synthesis"] != model[key]["synthesis"]:
                raise ValueError("Wound control changed")
    for lo, hi in BANDS:
        for name in sorted({key[0] for key in base}):
            for strength in ("all", "strong", "soft"):
                keys = [k for k in base if k[0] == name and lo <= k[1] <= hi and
                        (strength == "all" or (k[2] >= 91 if strength == "strong" else k[2] <= 56))]
                if not keys:
                    continue
                for metric in METRICS:
                    x = np.asarray([[float(data[k][metric]) for data in models] for k in keys])
                    if not np.isfinite(x).all():
                        raise ValueError(f"Non-finite {name} {metric}")
                    a = abs(x) if metric != "body_level" else x
                    yield (lo, hi, name, strength, metric, len(x),
                           *a.mean(axis=0), *x.mean(axis=0), *(a < a[:, :1]).sum(axis=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--variants", nargs="+", default=list("JMPD"))
    args = parser.parse_args()
    models = [table(args.folder/(v+".csv")) for v in args.variants]
    if table(args.folder/"s.csv") != models[0]:
        raise ValueError("Baseline differs from independent stable engine")
    with args.output.open("x", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lo", "hi", "name", "strength", "metric", "n"] +
                   [field + v for field in ("value_", "signed_", "smaller_") for v in args.variants])
        w.writerows(summary(models))


if __name__ == "__main__":
    main()
