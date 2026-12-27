"""A10i. Separate first-key scheduling from A10e/f's receiver causality question."""

import argparse
from pathlib import Path

import numpy as np

from research.experiments import prefix
from research.framework import observation

from .. import isolate
from . import models
from .models import ledger, require
from .proof import read


def config(root, n):
    models.verify(root / "engines", n)
    return {
        "folder": root / "engines" / n,
        "target": root / "isolated" / ("probe_" + n),
        "scripts": [__file__, isolate.__file__, models.__file__, models.PLAN],
        "sources": {s: (isolate.HERE / s).read_bytes() for s in ("isolate.cpp", "CMakeLists.txt")},
        "stimulus": "".join(" ".join(map(str, row)) + "\n" for row in isolate.GRID).encode(),
        "label": "A10i-" + n,
        "outputs": {"isolate": [isolate.OUTPUT]},
    }


def isolated(root):
    work = root / "isolated"
    work.mkdir()
    for name in models.BANKS:
        observation.run(**config(root, name), jobs=2)
        print("observed", name, flush=True)


def analyze_bank(root):
    records, data, alerts = {}, {}, []
    for name in models.BANKS:
        kwargs = config(root, name)
        proof = observation.verify(**kwargs)
        f = kwargs["target"] / isolate.OUTPUT
        state = np.fromfile(f, dtype="<f4").reshape(len(isolate.GRID), 3, 130)
        data[name] = state
        rows = [isolate.compare(r, cond[-2]) for r, cond in zip(state, isolate.GRID, strict=True)]
        differences = isolate.summary(rows)
        for entry in differences.values():
            if "first" in entry:
                entry["first"] = list(entry["first"])
        narrow, wide = (state[[s[1] == i for s in isolate.GRID]] for i in (1, 2))
        between = list(isolate.differences(narrow, wide))
        changes = [diff["different"] for diff in differences.values()]
        if between[0] or (name == "base" and differences["future"]["different"] != 432):
            alerts.append(name + "_control")
        if name != "base" and any(changes):
            alerts.append(name + "_split")
        records[name] = {
            "binary": proof["result"]["outputs"]["isolate"]["binary"]["sha256"],
            "record": ledger.digest(f),
            "width": between,
            "differences": differences,
            "stamp": ledger.digest(kwargs["target"] / "finish.json"),
        }
    for name, values in data.items():
        records[name]["against_off"] = list(isolate.differences(values, data["off"]))
    if records["zero"]["against_off"][0]:
        alerts.append("zero_not_off")
    return {"conditions": len(isolate.GRID), "records": records, "holds": alerts}


def sources(root):
    return {
        "code": ledger.digest(__file__),
        "plan": ledger.digest(models.PLAN),
        "models": models.instruments(root)[1],
        "tools": {
            Path(p).name: ledger.digest(p)
            for p in (
                prefix.__file__,
                prefix.partition.__file__,
                prefix.native.__file__,
                models.__file__,
                ledger.__file__,
            )
        },
    }


def public(root):
    dest = root / "prefix"
    dest.mkdir()
    inputs = sources(root)
    ledger.write_new(dest / "start.json", inputs)
    hashes = {}
    for name in models.ORDINARY:
        lib = models.verify(root / "engines", name)
        path = dest / (name + ".json")
        ledger.write_new(path, prefix.run(lib))
        hashes[path.name] = ledger.digest(path)
        print(name, flush=True)
    require(inputs == sources(root), "Engine inputs changed")
    ledger.write_new(dest / "finish.json", hashes)


def summarize(name, data):
    require(
        len(data["records"]) == 64 and data["summary"] == prefix.summarize(data["records"]),
        "Wrong stimuli or summary in " + name,
    )
    cases = data["records"]
    expected = {
        f"{r}-{b}-{t}-{int(k)}-{cc}"
        for r in prefix.RATES
        for b in prefix.BACKENDS
        for t in prefix.SECONDS
        for k in (False, True)
        for cc in (0, 127)
    }
    require(
        set(cases) == expected and all(len(item["sha256"]) == 3 for item in cases.values()), "Mismatched IDs"
    )
    changes = {kind: sum(bool(r["checks"][kind]["count"]) for r in cases.values()) for kind in prefix.CHECKS}
    return {
        "cases": len(cases),
        "changed": changes,
        "details": data["summary"],
        "before_cc": sum(r["before_cc"] for r in cases.values()),
    }


def analyze_public(root):
    dest = root / "prefix"
    start, files = [read(dest / f"{k}.json") for k in ("start", "finish")]
    require(start == sources(root), "Changed inputs")
    raw, output, alerts = {}, {}, []
    for name in models.ORDINARY:
        path = dest / (name + ".json")
        require(ledger.digest(path) == files[path.name], "Changed prefix data")
        data = read(path)
        require(data["binary"]["sha256"] == start["models"][name], "Wrong shared library")
        item = output[name] = summarize(name, data)
        raw[name] = data
        if item["before_cc"]:
            alerts.append(name + "_before_cc")
        if name in ("base", "entry"):
            if (
                item["changed"]["cut_prefix"] != 16
                or data["summary"]["strike-127"]["cut_prefix"]["changed"] != 16
            ):
                alerts.append(name + "_control")
        elif any(item["changed"].values()):
            alerts.append(name + "_partition")
    for name, parent in (
        ("entry", "base"),
        ("entry36", "direct36"),
        ("zero", "off"),
        ("direct36", "base"),
        ("zero", "base"),
    ):
        one, other = raw[parent], raw[name]
        require(one["levels"] == other["levels"], "Lift offsets changed")
        changed = [id for id, row in one["records"].items() if row != other["records"][id]]
        output[name]["different_from_" + parent] = len(changed)
        if changed and (name, parent) not in (("direct36", "base"), ("zero", "base")):
            alerts.append(name + "_against_" + parent)
    return {"sources": start, "files": files, "records": output, "holds": alerts}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("isolated", "public", "replay", "verify"))
    p.add_argument("root", type=Path)
    a = p.parse_args()
    if a.action == "isolated":
        isolated(a.root)
        print(analyze_bank(a.root)["holds"])
    elif a.action == "public":
        public(a.root)
        print(analyze_public(a.root)["holds"])
    else:
        result = {"id": "A10i", "isolated": analyze_bank(a.root), "public": analyze_public(a.root)}
        path = a.root / "causality.json"
        if a.action == "verify":
            require(result == read(path), "Causality summary differs")
        else:
            ledger.write_new(path, result)
        print(result["isolated"]["holds"], result["public"]["holds"])
