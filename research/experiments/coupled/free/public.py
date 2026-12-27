"""R38k. Check every archived ABI hash and every block comparison on the new builds."""

import argparse
from pathlib import Path

from research.framework import provenance as ledger
from research.reproduce import canonical

from ..instrument import blocks, proof
from . import variants


def inputs(root, reference):
    originals = proof.read(reference / "blocks.json")
    proof.check(
        originals["metric"] == ledger.digest(blocks.__file__)
        and originals["study"] == "R38e"
        and originals["parts"] == list(blocks.PARTS)
    )
    engines, parents = {}, {}
    for baseline in sorted(set(variants.PARENTS.values())):
        path = variants.verify(reference / "engines", baseline)
        parent = originals["results"][baseline]
        summary = proof.abi(parent, ledger.digest(path))
        proof.check(summary["checks"] == 216 and not summary["unequal"])
        parents[baseline] = summary
    for name in variants.PARENTS:
        engines[name] = variants.verify(root / "engines", name)
    return (
        engines,
        originals,
        {
            "id": "R38k",
            "parts": list(blocks.PARTS),
            "script": ledger.digest(__file__),
            "engine": {k: ledger.digest(v) for k, v in engines.items()},
            "plan": ledger.digest(variants.PLAN),
            "reference": ledger.digest(reference / "blocks.json"),
            "method": originals["metric"],
            "parent": parents,
        },
    )


def verify(root, reference, out):
    engines, original, stamp = inputs(root, reference)
    start = proof.read(out / "start.json")
    done = proof.read(out / "finish.json")
    proof.check(
        start["identity"] == stamp
        and done["hashes"] == {n: ledger.digest(out / (n + ".json")) for n in ("start", *engines)}
    )
    summaries = {}
    for name, parent in variants.PARENTS.items():
        base = original["results"][parent]
        item = proof.read(out / (name + ".json"))
        summary = proof.abi(item, stamp["engine"][name])
        proof.check(summary["checks"] == 216 and canonical(base["controls"]) == canonical(item["controls"]))
        changes = []
        for left, right in zip(base["data"], item["data"], strict=True):
            condition = ["backend", "rate", "param", "frames"]
            proof.check(all(left[k] == right[k] for k in condition))
            if left != right:
                changes.append(
                    {k: right[k] for k in (*condition, "sha", "peak", "split")} | {"previous": left["sha"]}
                )
        summaries[name] = {
            **summary,
            "different": changes,
            "same_hash": summary["hash"] == stamp["parent"][parent]["hash"],
        }
    return {"start": start, "done": done, "results": summaries}


def measure(root, reference, out):
    engines, _, stamp = inputs(root, reference)
    out.mkdir(parents=True)
    ledger.write_new(
        out / "start.json", {"identity": stamp, "time": ledger.timestamp(), "host": ledger.environment()}
    )
    for name, path in engines.items():
        item = blocks.measure(path)
        ledger.write_new(out / (name + ".json"), item)
        print(name, item["comparisons"], item["failures"], flush=True)
    proof.check(stamp == inputs(root, reference)[2])
    ledger.write_new(
        out / "finish.json",
        {
            "time": ledger.timestamp(),
            "hashes": {n: ledger.digest(out / (n + ".json")) for n in ("start", *engines)},
        },
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("reference", type=Path)
    cli.add_argument("--replay", action="store_true")
    a = cli.parse_args()
    folder = a.root / "public"
    if not a.replay:
        measure(a.root, a.reference, folder)
    report = verify(a.root, a.reference, folder)
    target = folder / "summary.json"
    if a.replay:
        proof.check(report == proof.read(target))
    else:
        ledger.write_new(target, report)
    failures = [k for k, v in report["results"].items() if v["unequal"] or v["different"] or not v["same_hash"]]
    print("Changed", failures, ledger.digest(target))
    if failures:
        raise SystemExit(1)
