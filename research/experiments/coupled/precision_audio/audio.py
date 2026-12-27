"""Validate R38e/f/g first, then use the unmodified R38d audio path."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time

from research.experiments.velocity import compare
from research.framework import provenance as ledger, variant
from research.reproduce import canonical

from .. import evidence
from ..instrument import proof
from ..precision import variants

PLAN = ledger.ROOT / "docs/rd07/precision-audio-plan.md"
NAMES = ("control", "D1", "D3", "F1", "F3")
require = compare.require


def gates(single, repeat):
    require(single["n"] == 3432 and single["pass"] and single["diagnostics"]
            and not single["combined"], "Single-strike failure")
    for label, n in (("ordinary", 792), ("stress", 396)):
        group = repeat[label]
        require(group["n"] == n and not group["failed"] and not any(group["violations"].values()),
                f"Restrike failure: {label}")


def instruments(args):
    root = args.precision
    engines = root / "engines"
    archive = root / "evidence.json"
    expected = evidence.assemble(root, args.transfers, args.earlier, args.inputs)
    require(canonical(expected) == canonical(proof.read(archive)), "Changed R38e/f/g evidence")
    reports = expected["reports"]
    blocks = reports["blocks"]
    require(blocks["parts"] == list(proof.blocks.PARTS), "Changed ABI partitioning")
    paths, tags = {}, {}
    for name in NAMES:
        method = variants.old if name == "control" else variants
        path = paths[name] = method.verify(engines, name)
        tag = variant.identity(engines / name)
        tag.pop("changes")
        tags[name] = dict(tag, dll=ledger.digest(path), archive=ledger.digest(archive), runner=ledger.digest(__file__))
        if name == "control":
            continue
        single = reports["single"]["methods"][name]["common"]
        repeat = reports["repeat"]["methods"][name]["common"]
        gates(single["all"], repeat)
        abi = proof.abi(blocks["results"][name], tags[name]["dll"])
        require(abi["checks"] == 216 and abi["unequal"] == 0, "ABI split mismatch")
        tags[name].update(abi=abi, single=single["hash"], repeat=repeat["hash"])
    return paths, tags


def parser(doc):
    p = argparse.ArgumentParser(description=doc)
    p.add_argument("folder", type=Path)
    for key, default in (("precision", "r38e/full1"), ("transfers", "r38g/full1"),
                         ("earlier", "r38/full1"), ("inputs", "r38/dynamic"),
                         ("original", "dynamic37/shared-1")):
        p.add_argument("--" + key, type=Path, default=Path("artifacts/rd07") / default)
    return p


def available(check):
    """Use two idle slots only when a single test remains in the serial build loop."""
    for name in NAMES:
        folder = check / name
        if not (folder / "result.json").exists():
            log = folder / "check.log"
            text = log.read_bytes() if log.exists() else b""
            return b"23/24 Test" in text and b"24/24 Test" not in text
    return True


def measure(args, paths, tags):
    # Same cases, engine reset, observations and record format as compare.measure.
    # Admit work between trials so regression builds can use all three slots.
    root = args.folder / "sound"
    require(not args.share or args.jobs <= 2, "Reserve one slot for CTest")
    original, cases = compare.old_cohort(args.original)
    banks = {k: compare.Batch(v, backend="avx2") for k, v in paths.items()}
    config = banks["control"].descriptor
    require(all(b.descriptor == config for b in banks.values()) and config["rate"] == 48000, "Settings differ")
    start = dict(id="R38h", started=ledger.timestamp(), jobs=args.jobs, share=args.share, backend=config,
                 samples="raw float32, stereo", names=list(paths), control="control", plan=ledger.digest(PLAN),
                 scripts=compare.sources(), original=original, instruments=tags, environment=ledger.environment())
    root.mkdir(parents=True)
    ledger.write_new(root / "start.json", start)

    def one(case):
        while args.share and not available(args.folder / "check"):
            time.sleep(2)
        return compare.one(case, banks, "control")

    rows = root / "rows.jsonl"
    with rows.open("x", encoding="utf8", newline="\n") as fp, ThreadPoolExecutor(args.jobs) as pool:
        for i, row in enumerate(pool.map(one, cases), 1):
            print(json.dumps(row, default=compare.plain, allow_nan=False, separators=(",", ":")), file=fp, flush=True)
            if i % 100 == 0:
                print("R38h", i, flush=True)
    require(start["scripts"] == compare.sources() and start["plan"] == ledger.digest(PLAN), "Changed analysis")
    ledger.write_new(root / "finish.json", dict(rows=ledger.digest(rows), start=ledger.digest(root / "start.json"),
                                               count=len(cases)))


if __name__ == "__main__":
    p = parser(__doc__)
    p.add_argument("--jobs", type=int, choices=(1, 2, 3), default=3)
    p.add_argument("--share", action="store_true", help="Wait for two idle regression slots")
    args = p.parse_args()
    paths, tags = instruments(args)
    target = args.folder / "sound"
    measure(args, paths, tags)
    print(compare.load(target, "R38h", PLAN, tags)[1]["rows"])
