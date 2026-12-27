"""R44a. Reuse the exact R42 request, event order and analysis for all sixteen combinations."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research.framework import provenance as ledger
from research.reproduce import canonical

from .. import compare
from ..response import study as reference
from . import split

require = compare.require
ORIGINAL = {0: "control", 3: "speed", 12: "command", 15: "near"}


def settings(root, old, history):
    require(__debug__, "Enable integrity checks")
    source, finish, _, rows = reference.read(old, history)
    lib, details = split.identity(root / "engine")
    hook = split.Probe(lib)
    require(source["abi"] == hook.bank.descriptor, "Different ABI settings")
    prior, cases = compare.old_cohort(history)
    require(source["source"] == prior, "Different baseline cohort")
    plan = {
        "id": "R44a",
        "factors": list(split.FACTORS),
        "labels": list(split.LABELS),
        "split": "development",
        "source": source["source"],
        "request": source["curves"],
        "input": source["events"],
        "capture": finish,
        "scripts": {
            **reference.identities(),
            **{
                Path(p).resolve().relative_to(ledger.ROOT).as_posix(): ledger.digest(p)
                for p in (split.__file__, reference.__file__, __file__)
            },
        },
        "instrument": details,
        "abi": source["abi"],
        "plan": ledger.digest(split.PLAN),
    }
    return plan, hook, list(zip(cases, rows, strict=True))


def inputs(prior, mask):
    values = prior["parameters"]
    return {
        "velocity_m_s": values["speed" if mask & 1 else "unchanged"]["velocity_m_s"],
        "pressure": values["command" if mask & 4 else "unchanged"]["pressure"],
        "K": values[reference.FACTORS[(mask >> 1) & 3]]["K"],
        "tint": values["command" if mask & 8 else "unchanged"]["tint"],
    }


def validate(result, prior):
    for name in ("id", "key", "sha", "set", "v", "real", "t", "ped", "mid", "dyn"):
        if name in prior:
            require(prior[name] == result[name], "Observation mismatch")
    require(result["near"] == prior["request"]["near"], "Different command input")
    seen = {}
    for i, arm in enumerate(split.LABELS):
        target = inputs(prior, i)
        require(result["parameters"][arm] == target, "Unexpected launch or cross-talk")
        digest = result[arm]["hash"]
        require(
            seen.setdefault(tuple(target.values()), digest) == digest,
            "Changed PCM under identical coefficients",
        )
        if i in ORIGINAL:
            require(result[arm] == prior[ORIGINAL[i]], f"Changed R42 measurement under {arm}")


def render(item, hook):
    source, prior = item
    target = prior["request"]["near"]
    banks = {name: split.Arm(hook, prior["v"], target, i) for i, name in enumerate(split.LABELS)}
    result = compare.one(source, banks, split.LABELS[0])
    result.update(parameters={k: v.observed for k, v in banks.items()}, near=target)
    line = json.dumps(result, allow_nan=False, default=compare.plain, separators=(",", ":"))
    validate(json.loads(line), prior)
    return line


def run(root, old, history, jobs):
    begin = time.monotonic()
    plan, hook, data = settings(root, old, history)
    path = root / "render"
    path.mkdir()
    ledger.write_new(
        path / "start.json",
        {
            "plan": plan,
            "started": ledger.timestamp(),
            "workers": jobs,
            "revision": ledger.git("rev-parse", "HEAD"),
            "host": ledger.environment(),
        },
    )
    with ThreadPoolExecutor(jobs) as pool, (path / "rows.jsonl").open("x", encoding="utf8", newline="\n") as f:
        for i, line in enumerate(pool.map(lambda item: render(item, hook), data), 1):
            print(line, file=f)
            if i % 50 == 0 or i in (1, 90, 970):
                print(i, flush=True)
    require(settings(root, old, history)[0] == plan, "Inputs changed during measurement")
    ledger.write_new(
        path / "finish.json",
        {
            "rows": ledger.digest(path / "rows.jsonl"),
            "start": ledger.digest(path / "start.json"),
            "seconds": time.monotonic() - begin,
            "count": len(data),
            "recipe": canonical(plan),
        },
    )


def read(root, old, history):
    plan, _, data = settings(root, old, history)
    path = root / "render"
    end = json.loads((path / "finish.json").read_bytes())
    start = json.loads((path / "start.json").read_bytes())
    require(
        start["plan"] == plan
        and end["recipe"] == canonical(plan)
        and end["count"] == len(data) == 970
        and end["start"] == ledger.digest(path / "start.json")
        and end["rows"] == ledger.digest(path / "rows.jsonl"),
        "Different recording or simulation",
    )
    rows = []
    with (path / "rows.jsonl").open(encoding="utf8") as f:
        for line, (_, prior) in zip(f, data, strict=True):
            row = json.loads(line)
            validate(row, prior)
            rows.append(row)
    return start, end, rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "old", "history"):
        p.add_argument(arg, type=Path)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 5))
    a = p.parse_args()
    run(a.root, a.old, a.history, a.jobs)
    print(read(a.root, a.old, a.history)[1])
