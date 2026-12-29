"""R38m. Retain all R38k CTest failures and independently repeat the long CLI analysis once."""

import argparse
import os
from datetime import datetime
from pathlib import Path

from research.experiments import regression_summary as archive
from research.framework import provenance as ledger

from .. import timeout as old
from . import variants

read, require = old.proof.read, old.require
PLAN = ledger.ROOT / "docs/rd07/free-timeout-plan.md"
PRIOR = ledger.ROOT / "research/measurements/rd07/precision-timeout.json"
ORDER = ("control", "L1", "V1", "V3")


def paths(root):
    pairs = {"control": (root / "r38h/check/control", root / "r38e/full1/engines/control")}
    for name in ORDER[1:]:
        pairs[name] = root / "free-check38/check" / name, root / "free38/full2/engines" / name
    return pairs


def identity(root):
    pairs = paths(root)
    for name in ORDER[1:]:
        variants.verify(pairs[name][1].parent, name)
    evidence = archive.manifest(pairs)
    data = evidence["results"]
    previous = read(PRIOR)
    before = previous["start"]["plan"]
    require(
        before["version"] == "R38j"
        and before["script"] == ledger.digest(old.__file__)
        and before["limit"] == old.LIMIT == 150
        and old.EXE == archive.EXE,
        "Different analysis code",
    )
    require(previous == read(root / "r38j/first/summary.json"), "Wrong R38j archive")
    require(
        previous["results"]["control"]["status"] == "finished"
        and all(previous["results"][k]["status"] == "timeout" for k in ("D1", "D3")),
        "Wrong comparison",
    )
    reference = before["details"]["control"]
    require(
        reference["exe"] == data["control"]["cli"]
        and reference["original"]["record"] == data["control"]["suite"]["record"],
        "Control identity",
    )
    require(
        len({data[n]["command"] for n in ORDER[1:]}) == 1 and all(data[n]["workers"] == 2 for n in ORDER[1:]),
        "Changed CTest command for candidates",
    )
    for folder, _ in pairs.values():
        require(
            ledger.digest(folder / old.SCORE) == reference["score"]
            and ledger.digest(folder / "tests/repertoire.py") == reference["test"],
            "Changed score/test",
        )
    return {
        "id": "R38m",
        "order": list(ORDER),
        "protocol": ledger.digest(PLAN),
        "script": ledger.digest(__file__),
        "analyze": ledger.digest(old.__file__),
        "evidence": evidence,
        "previous": ledger.digest(PRIOR),
        "score": reference["score"],
        "test": reference["test"],
        "limit": old.LIMIT,
    }


def files(out):
    return {n: ledger.digest(out / (n + ".json")) for n in ("start", *ORDER)}


def run(root, out):
    require(
        all(
            os.environ.get(k) == "1"
            for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "PYTHONDONTWRITEBYTECODE")
        ),
        "Use restricted workers",
    )
    plan = identity(root)
    out.mkdir(parents=True)
    ledger.write_new(
        out / "start.json", {"plan": plan, "host": ledger.environment(), "time": ledger.timestamp()}
    )
    for n, (folder, _) in paths(root).items():
        require(
            ledger.digest(folder / old.EXE) == plan["evidence"]["results"][n]["cli"]["sha256"],
            "Changed executable",
        )
        record = old.call(folder)
        ledger.write_new(out / (n + ".json"), record)
        print(n, record["status"], round(record["seconds"], 3), flush=True)
    require(identity(root) == plan, "Inputs changed during measurement")
    ledger.write_new(out / "done.json", {"files": files(out), "time": ledger.timestamp()})


def replay(root, out):
    end = read(out / "done.json")
    require(end["files"] == files(out), "Changed record")
    start = read(out / "start.json")
    require(start["plan"] == identity(root), "Changed sources")
    ref = read(PRIOR)["results"]["control"]
    results = {n: read(out / (n + ".json")) for n in ORDER}
    checks = {}
    later = datetime.fromisoformat(end["time"])
    for n, r in reversed(list(results.items())):
        begin = datetime.fromisoformat(r["started"])
        require(r["seconds"] > 0 and r["status"] in ("finished", "failed", "timeout"), "Invalid observation")
        require((later - begin).total_seconds() + 1.0 >= r["seconds"], "Overlapping calls")
        later = begin
        if r["status"] == "timeout":
            require(r["code"] is None and r["seconds"] >= old.LIMIT, "Not a timeout")
        elif r["status"] == "finished":
            require(r["code"] == 0 and r["stdout"]["bytes"] > 0, "Missing output")
            ok = r["notes"] > 0 and -60 < r["rms"] < -6 and r["peak"] < 0 and r["limited"] == 0
            require(not r["checks"] or ok, "Invalid CLI values")
            checks[n] = {"length": all(r[k] == ref[k] for k in ("notes", "frames")), "signal": r["checks"]}
            if n == "control":
                checks[n]["same_output"] = r["stdout"] == ref["stdout"]
        else:
            require(r["code"] not in (None, 0), "Expected failure")
    require(later >= datetime.fromisoformat(start["time"]), "Start after first observation")
    return {"start": start, "done": end, "results": results, "checks": checks}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "run", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--exclusive", action="store_true")
    args = parser.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    if args.mode == "check":
        print({k: v["suite"]["issues"] for k, v in identity(root)["evidence"]["results"].items()})
    else:
        if args.mode == "run":
            require(args.exclusive, "Stop all other experiments")
            run(root, out)
        result = replay(root, out)
        dest = out / "summary.json"
        if args.mode == "run":
            ledger.write_new(dest, result)
        require(result == read(dest), "Different replay")
        print(ledger.digest(dest), result["checks"])
