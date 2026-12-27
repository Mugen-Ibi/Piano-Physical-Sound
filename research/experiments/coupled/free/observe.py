"""R38k. Reuse the original force, trajectory and restrike observers byte for byte except the packed read."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research.framework import observation, variant
from research.framework import provenance as ledger

from ..precision import capture, repeat
from . import variants

CASES = {"probes": 3432, "repeat": 1188}
ANCHOR = """            const auto &part = k.mechanical[m.group*lanes+n];
            const auto &a = j < 3 ? part.normal[j] : j == 3 ? part.side : k.auxiliary;"""
PACKED = "            const auto a = k.coordinate(m.group,n,j);"


def project(root, reference, name, group):
    parent = variants.PARENTS[name]
    variants.verify(root / "engines", name)
    if group == "probes":
        orig = capture.project(reference / "engines", reference / "probes", parent)
    elif group == "repeat":
        orig = repeat.project(reference, parent)
    else:
        raise ValueError(group)
    _, _, scripts, sources, stimulus, _, outputs = orig
    # Source identity is always recorded, even for the unchanged scalar observer.
    if name.startswith("V"):
        changed = variant.Edit("probe.cpp", ANCHOR, PACKED).apply(sources["probe.cpp"].decode("utf8"))
        sources["probe.cpp"] = changed.encode("utf8")
    scripts = [*scripts, __file__, variants.__file__, variants.PLAN, reference / group / parent / "finish.json"]
    return (
        root / "engines" / name,
        root / group / name,
        scripts,
        sources,
        stimulus,
        f"R38k-{group}-{name}",
        outputs,
    )


def run(root, reference, name, jobs):
    for group in CASES:
        design = project(root, reference, name, group)
        observation.run(*design, jobs)
        observed = observation.verify(*design)
        print(group, name, observed["result"]["elapsed"], flush=True)


def files(output):
    return {k: v for p in output["result"]["outputs"].values() for k, v in p["files"].items()}


def compare(root, reference, name, group):
    parent = variants.PARENTS[name]
    previous = (
        capture.verify(reference / "engines", reference / "probes", parent)
        if group == "probes"
        else repeat.verify(reference, parent)
    )
    current = observation.verify(*project(root, reference, name, group))
    x, y = files(previous), files(current)
    expected = {width + ext for width in capture.WIDTHS for ext in (".csv", ".f64")}
    if (
        set(x) != expected
        or set(y) != expected
        or previous["start"]["design"]["input"] != current["start"]["design"]["input"]
    ):
        raise ValueError("Different inputs or observations")
    for width in capture.WIDTHS:
        with (root / group / name / (width + ".csv")).open("rb") as f:
            if sum(1 for _ in f) != 1 + CASES[group]:
                raise ValueError("Missing observations")
    return {
        "n": CASES[group],
        "parent": parent,
        "old": x,
        "new": y,
        "changed": [k for k in sorted(x) if x[k] != y[k]],
        "start": current["result"]["start"],
        "end": ledger.digest(root / group / name / "finish.json"),
        "input": current["start"]["design"]["input"],
        "sources": current["start"]["design"]["generated"],
        "programs": {k: v["binary"] for k, v in current["result"]["outputs"].items()},
    }


def audit(root, reference, names):
    data = {n: {g: compare(root, reference, n, g) for g in CASES} for n in names}
    holds = [(k, g) for k, row in data.items() for g, v in row.items() if v["changed"]]
    return {
        "id": "R38k",
        "script": ledger.digest(__file__),
        "protocol": ledger.digest(variants.PLAN),
        "engines": data,
        "changes": [list(x) for x in holds],
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--jobs", type=int, default=1, choices=range(1, 7))
    p.add_argument("--parallel", type=int, default=1, choices=range(1, 4))
    p.add_argument("--names", nargs="+", choices=tuple(variants.PARENTS), default=tuple(variants.PARENTS))
    p.add_argument("--replay", action="store_true")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    if len(a.names) != len(set(a.names)):
        p.error("Use each name once")
    if not a.replay:
        with ThreadPoolExecutor(a.parallel) as pool:
            list(pool.map(lambda k: run(a.root, a.reference, k, a.jobs), a.names))
    data = audit(a.root, a.reference, a.names)
    if a.output:
        ledger.write_new(a.output, data)
    print("Different measurements", data["changes"])
    if data["changes"]:
        raise SystemExit(1)
