"""Summarize paired predictions for two successive held-out sets and a second instrument."""
import argparse
import numpy as np
from acoustics import read_results, compare


def paired(reference, candidates):
    tables = [read_results(name) for name in [reference, *candidates]]
    for observations in zip(*tables, strict=True):
        for field in ["B", *(f"h{i}_db" for i in range(1, 9))]:
            if any(row[field] is None for row in observations):
                for row in observations:
                    row[field] = None
    metrics = [compare(tables[0], data) for data in tables[1:]]
    print(reference, *candidates)
    for column in metrics[0]:
        values = np.array([metric[column] for metric in metrics])
        print(column, values.shape[1], *np.mean(values, axis=1).round(2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--crown", action="store_true", help="compare the treble candidate with ring and 0.1")
    group.add_argument("--release", action="store_true", help="compare the release with crown and 0.1")
    args = parser.parse_args()
    models = ("seventh", "ring", "crown") if args.crown else ("seventh", "rail", "ring")
    if args.release:
        models = ("seventh", "crown", "bronze")
    for suffix in ["", "-validation", "-test", "-reserve"]:
        paired("iowa"+suffix, [name+suffix for name in models])
        print()
    paired("c5-reference", ["c5-"+name for name in models])
