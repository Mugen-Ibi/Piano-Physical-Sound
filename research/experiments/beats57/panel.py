"""R57a. Fixed development controls for partial-envelope measurements."""

import argparse
import sys
from pathlib import Path

import numpy as np

from research.experiments.bridge53 import model
from research.experiments.strike48 import cohort as h

from . import recovery

p, require = h.p, h.require
# Pin the 402 measured rows. The timestamp and elapsed time in done.json vary on replay.
PIN = "a8439b5eb2b2b135493e65a80d7d933caad4c9f5d2692113c928ace921556756"


def verify():
    for fs in (44100, 48000):
        t = np.arange(3 * fs) / fs - 0.5
        f = recovery.frequencies(36)[4]
        for beat in (False, True):
            x = np.cos(2 * np.pi * f * t)
            if beat:
                x += 0.5 * np.cos(2 * np.pi * (f + 1) * t)
            else:
                x *= np.exp(-t)
            x[t < 0] = 0
            result = recovery.measure(np.column_stack((x, -x)), fs, 0.5, 36)
            for w in ("160", "240", "320"):
                a = result[w]
                require(a["clean"][4], "Injected tone")
                if beat:
                    window = np.hanning(round(fs * int(w) / 1000))
                    ratio = 0.5 * abs(window @ np.exp(2j * np.pi * np.arange(len(window)) / fs)) / window.sum()
                    target = 20 * np.log10((1 + ratio) / (1 - ratio))
                    require(abs(a["recovery_db"][4] - target) < 0.002, "Beat depth")
                else:
                    require(a["ripple_db"][4] < 0.001 and a["recovery_db"][4] == 0, "Exponential")
                    require(abs(a["final_change_db"][4] + 20 * 1.64 / np.log(10)) < 0.001, "Slope")


def controls(root):
    saved = root / "dev/control"
    require(p.digest(saved / "rows.json") == PIN, "R53c control")
    result = h.read(saved / "done.json")["result"]
    require(all(result[k] == p.digest(saved / (k + ".json")) for k in ("start", "rows")), "Edited")
    batch, identity = h.provenance(root / "engines", model.SUITE, "control", "dev")
    require(identity == h.read(saved / "start.json")["identity"], "Provenance")
    rows = [r for r in h.read(saved / "rows.json") if r["style"] == "NO" and 21 <= r["keys"][0] <= 60]
    groups = {(r["keys"][0], r["id"].split("_")[3]) for r in rows}
    require(len(rows) == 42 and groups == {(k, d) for k in range(21, 61, 3) for d in "PMF"}, "Panel")
    return batch, rows


def one(row, batch):
    perf, wav, gesture = h.performance(row)
    on, off, key, _ = perf.notes[0]
    sr, recorded = h.m.fs.read(wav, seconds=6)
    digest, y = batch.performance(*gesture)
    require(digest == row["synth"], "Render")
    data = {k: row[k] for k in ("id", "keys", "velocities", "pedal", "flags", "offsets_ms", "real", "synth")}
    for name, fs, wave, delay in zip(
        ("real", "control"), (sr, h.pcm.RATE), (recorded, y), row["offsets_ms"], strict=True
    ):
        x = h.c.highpass(fs, wave)[: round(off * fs)]
        t = on + 0.001 * delay
        measured = recovery.measure(x, fs, t, key)
        require(measured["240"] is not None, "Short hold")
        if "_P_S0_M36_" in row["id"]:
            measured["modes"] = recovery.modes36(x, fs, t)
            measured["original_recovery_db"] = recovery.original36(x, fs, t)
        data[name + "_metrics"] = measured
    return data


def run(root, out):
    verify()
    batch, rows = controls(root)
    files = (
        __file__,
        recovery.__file__,
        Path(__file__).with_name("plan.md"),
        h.__file__,
        h.c.__file__,
        model.__file__,
    )
    data = {
        "id": "R57a",
        "control": PIN,
        "host": p.environment(),
        "ledger": p.digest(root / "dev/control/done.json"),
        "python": sys.version,
        "numpy": np.__version__,
        "scripts": {Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f) for f in files},
        "rows": [one(r, batch) for r in rows],
    }
    require(controls(root)[1] == rows, "Changed control during measurement")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        p.write_new(out, data)
    require(h.read(out) == data, "Rerun")
    print(p.digest(out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    run(args.root, args.out)
