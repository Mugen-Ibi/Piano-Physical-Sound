"""R42. Hold out contiguous keyboard blocks for the B1-to-MIDI diagnostic."""

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.framework import native
from research.framework import provenance as ledger
from research.framework.render import Batch
from research.reproduce import canonical

from .. import compare
from ..law.audio import unshifted
from . import curves, probe

require = compare.require
FACTORS = ("unchanged", "speed", "command", "joint")
USUAL = ("control", "speed", "command", "near", "global")


def identities():
    return {
        **compare.sources(),
        **{
            Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p)
            for p in (
                __file__,
                probe.__file__,
                curves.__file__,
                native.__file__,
                unshifted.__code__.co_filename,
            )
        },
    }


def source_table(original):
    earlier, data = compare.old_cohort(original)
    events = unshifted((r, None, t, ev) for r, t, ev in data)
    for row, _, ev in data:
        attacks = [(e.number, e.value) for e in ev if e.kind == native.NOTE_ON and e.value != 0]
        require(attacks == [(row["key"], row["v"])], "Expected one attack with the stated velocity")
    return earlier, canonical(events), data, curves.tables([r for r, _, _ in data])


def validate(row, request):
    require(row["request"] == request, "Unexpected MIDI mapping")
    raw, near = row["v"], request["near"]
    info = row["parameters"]
    assignments = [(raw, raw), (raw, near), (near, raw), (near, near)]
    for name, (cmd, speed) in zip(FACTORS, assignments, strict=True):
        result = info[name]
        require(
            (result["command"], result["speed_index"], result["calls"], result["soft"], result["source"])
            == (cmd, speed, 1, 0, raw)
            and result["velocity_m_s"] > 0
            and result["K"] > 0
            and np.isfinite(list(result.values())).all(),
            "Invalid launch",
        )
    for key, first, second in (
        ("velocity_m_s", "unchanged", "command"),
        ("velocity_m_s", "speed", "joint"),
        ("pressure", "unchanged", "speed"),
        ("pressure", "command", "joint"),
    ):
        require(info[first][key] == info[second][key], "Unexpected cross-talk")
    for name, reference in [("unchanged", "control"), ("joint", "near")]:
        require(row["probe_hashes"][name] == row[reference]["hash"], "Probe changed PCM")
    for name, velocity in request.items():
        if velocity == raw:
            require(row[name]["hash"] == row["control"]["hash"], "Nonidentity with original command")
    if near == raw:
        require(row["speed"]["hash"] == row["command"]["hash"] == row["control"]["hash"], "Identity failed")


def observe(source, control, hook, tables):
    row, _, _ = source
    requested = curves.requested(tables, row)
    v, x = row["v"], requested["near"]
    tests = dict(zip(FACTORS, [(v, v), (v, x), (x, v), (x, x)], strict=True))
    instruments = {name: probe.Instrument(hook, v, *levels) for name, levels in tests.items()}
    banks = {
        "control": control,
        **instruments,
        **{name: probe.SetCommand(control, v, target) for name, target in requested.items()},
    }
    observed = compare.one(source, banks, "control")
    observed.update(request=requested, parameters={k: item.observed for k, item in instruments.items()})
    observed["probe_hashes"] = {key: observed.pop(key)["hash"] for key in ("unchanged", "joint")}
    validate(observed, requested)
    return observed


def run(root, original, jobs):
    tick = time.monotonic()
    folder = root / "render"
    paths, ids = probe.identity(root / "engines")
    prior, events, data, tables = source_table(original)
    control = Batch(paths["control"], backend="avx2")
    hook = probe.Probe(paths["probe"])
    config = control.descriptor
    require(
        config == hook.bank.descriptor and config["backend"] == "avx2" and config["rate"] == 48000,
        "Wrong engine settings",
    )
    folder.mkdir()
    ledger.write_new(folder / "curves.json", tables)
    start = {
        "id": "R42",
        "schema": 1,
        "source": prior,
        "events": events,
        "models": ids,
        "abi": config,
        "samples": "stereo f32",
        "plan": ledger.digest(probe.PLAN),
        "scripts": identities(),
        "curves": ledger.digest(folder / "curves.json"),
        "started": ledger.timestamp(),
        "environment": ledger.environment(),
        "jobs": jobs,
    }
    ledger.write_new(folder / "start.json", start)
    with (
        (folder / "rows.jsonl").open("x", encoding="utf8", newline="\n") as output,
        ThreadPoolExecutor(jobs) as pool,
    ):
        for i, result in enumerate(pool.map(lambda case: observe(case, control, hook, tables), data)):
            print(
                json.dumps(result, allow_nan=False, default=compare.plain, separators=(",", ":")),
                file=output,
                flush=True,
            )
            if (i + 1) % 50 == 0 or i in (0, 89, 969):
                print(i + 1, result["set"], flush=True)
    require(
        identities() == start["scripts"]
        and probe.identity(root / "engines")[1] == ids
        and start["plan"] == ledger.digest(probe.PLAN),
        "Inputs changed",
    )
    ledger.write_new(
        folder / "finish.json",
        {
            "start": ledger.digest(folder / "start.json"),
            "rows": ledger.digest(folder / "rows.jsonl"),
            "count": len(data),
            "elapsed": time.monotonic() - tick,
        },
    )


def read(root, original):
    folder = root / "render"
    prior, events, data, tables = source_table(original)
    end = json.loads((folder / "finish.json").read_bytes())
    start = json.loads((folder / "start.json").read_bytes())
    require(
        end["start"] == ledger.digest(folder / "start.json")
        and end["rows"] == ledger.digest(folder / "rows.jsonl")
        and start["id"] == "R42"
        and start["schema"] == 1
        and start["scripts"] == identities()
        and start["plan"] == ledger.digest(probe.PLAN)
        and start["curves"] == ledger.digest(folder / "curves.json")
        and start["models"] == probe.identity(root / "engines")[1]
        and start["events"] == events
        and start["source"] == prior
        and json.loads((folder / "curves.json").read_bytes()) == json.loads(json.dumps(tables)),
        "Different evidence",
    )
    rows = [json.loads(line) for line in (folder / "rows.jsonl").read_bytes().splitlines()]
    require(len(rows) == end["count"] == 970 and len({r["id"] for r in rows}) == 970, "Incomplete collection")
    for row, (old, t, _) in zip(rows, data, strict=True):
        require(
            row["t"] == t
            and all(
                row[k] == old[k]
                for k in ("id", "v", "real", "key", "set", "sha", "dyn", "mid", "ped")
                if k in old
            ),
            "Changed reference",
        )
        require(
            all(row["control"][k] == v for k, v in old["B"].items() if k in row["control"]),
            "Different R37d reference",
        )
        validate(row, curves.requested(tables, row))
    return start, end, tables, rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("original", type=Path)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    args = p.parse_args()
    run(args.root, args.original, args.jobs)
    print(read(args.root, args.original)[1])
