"""R45e. Archive the decomposition and replay it from both force and state witnesses."""

import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import acquire as a
from . import replay as r

p = a.p


def pair(features):
    return {str(k): r.contributions(*features[2 * i : 2 * i + 2]) for i, k in enumerate(a.KEYS)}


def differences(x, y):
    # This is a paired change, not a difference of two medians.
    out = {}
    for region in ("21-44", "45-68"):
        lo, hi = map(int, region.split("-"))
        labels = [str(k) for k in range(lo, hi + 1)]
        out[region] = {
            str(ms): {
                attr: {
                    s: r.describe([y[k][str(ms)][attr][s] - x[k][str(ms)][attr][s] for k in labels])
                    for s in r.STAGES
                }
                for attr in ("width", "part")
            }
            for ms in a.MS[1:]
        }
    return out


def identity(root):
    files = [Path(__file__), Path(r.__file__), Path(__file__).parent / "test_wire.py"]
    return {
        "schema": 1,
        "probe": p.digest(root / "proof.json"),
        "source": a.original.SOURCE,
        "inputs": a.inputs() | {f.relative_to(p.ROOT).as_posix(): p.digest(f) for f in files},
        "bands": r.BANDS,
        "engine": json.loads((root / "proof.json").read_bytes())["observations"],
    }


def calculate(root):
    stamp = identity(root)
    old = a.verified(root)
    material = {name: list(a.data(root / name / "states.f32", old[name])) for name in a.CASES}
    for x, y in zip(*material.values(), strict=True):
        a.require(x[:2] == y[:2] and np.array_equal(x[2], y[2]), "coefficients or inputs differ")
        if x[0][1] == 111:
            a.require(
                all(m.tobytes() == n.tobytes() for m, n in zip(x[2:], y[2:], strict=True)),
                "strong strike changed",
            )
    values = {}
    for name, items in material.items():
        values[name] = r.compute(items)
        print(name, "validated", len(values[name]), "transverse responses", flush=True)
    a.require(identity(root) == stamp, "observer changed")
    trials = {k: pair(v) for k, v in values.items()}
    archive = {"schema": 1, "features": values, "pairs": trials}
    summary = {k: r.summarize(v) for k, v in trials.items()}
    checks = {
        k: {
            "samples": sum(z["partials"] for z in rows) * 8 * len(a.MS),
            "max_relative_l2": max(max(z["errors"].values()) for z in rows),
            "histories": len(rows),
            "force_samples": len(rows) * a.CONTACT,
        }
        for k, rows in values.items()
    }
    return archive, dict(**stamp, checks=checks, models=summary, paired_change=differences(*trials.values()))


def exact(path, value, verify):
    if verify:
        text = json.dumps(value, ensure_ascii=False, indent=1, sort_keys=True, allow_nan=False) + "\n"
        a.require(text.encode() == path.read_bytes(), f"changed report {path.name}")
    else:
        p.write_new(path, value)
    return p.digest(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    folder = root / "report"
    start = folder / "start.json"
    if not args.verify:
        folder.mkdir()
        p.write_new(
            start, {"created": p.timestamp(), "system": p.environment(), "probe": p.digest(root / "proof.json")}
        )
    begin = time.monotonic()
    details, headline = calculate(root)
    headline["start"] = p.digest(start)
    headline["rows"] = exact(folder / "rows.json", details, args.verify)
    tag = exact(folder / "summary.json", headline, args.verify)
    if not args.verify:
        p.write_new(folder / "finish.json", {"summary": tag, "seconds": time.monotonic() - begin})
    a.require(json.loads((folder / "finish.json").read_bytes())["summary"] == tag, "changed receipt")
    print(tag, headline["checks"])


if __name__ == "__main__":
    main()
