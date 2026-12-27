"""R44d. Preserve weak/strong level contrast in an exploratory, four-session forced-choice pilot."""

import argparse
import json
from math import gcd
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from research.experiments import listen_pairs
from research.experiments.listening import present
from research.framework import provenance as ledger
from research.framework.render import Batch

from .. import compare, contrasts, observations
from . import measure

ear, pilot = listen_pairs.ear, listen_pairs.pilot
require, read = compare.require, measure.read
PLAN = ledger.ROOT / "docs/rd07/weak-listening-plan.md"
RATE = compare.RATE
LENGTH, START = round(0.6 * RATE), round(0.75 * RATE)
TOTAL = round(pilot.FMT["seconds"] * RATE)
NAMES = ("control", "curve")
REGIONS = {"bass": (30, 39), "mid": (52, 69), "high": (82, 99)}


def choose(rows):
    for source in ("b1", "maps"):
        lo, hi = compare.ENDPOINTS[source][0]
        records = [r for r in rows if r["set"] == source]
        pool = {a["key"]: (b, a) for a, b in contrasts.pairs(records, lo, hi)}
        require(len(pool) == (88 if source == "b1" else 20), "Incomplete pair universe")
        for region, slots in REGIONS.items():
            lower, upper = compare.BANDS[region]
            for slot in slots:
                k = min(
                    (k for k in pool if lower <= k <= upper),
                    key=lambda n: (pool[n][0]["v"] >= 32, abs(n - slot), n),
                )
                yield "target", source + "-" + region, pool.pop(k)
        k = min(pool, key=lambda n: (abs(n - 60), n))
        yield "positive", source + "-check", pool.pop(k)


def piece(signal, rate, onset):
    a, n = round(rate * onset), round(rate * 0.6)
    require(a >= 0 and a + n <= len(signal), "Incomplete early decay")
    y = observations.common.highpass(rate, signal)[a : a + n]
    if rate != RATE:
        factor = gcd(rate, RATE)
        y = resample_poly(y, RATE // factor, rate // factor, axis=0)
    require(len(y) >= LENGTH and np.isfinite(y).all(), "Short or invalid clip")
    y = y[:LENGTH].copy()
    ramp = np.linspace(1.0, 0.0, round(0.01 * RATE))
    y[-len(ramp) :] *= ramp[:, None]
    return y


def concatenate(weak, strong):
    out = np.zeros((TOTAL, 2), dtype=np.float32)
    out[:LENGTH] = weak
    out[START : START + LENGTH] = strong
    ramp = np.linspace(0.0, 1.0, round(0.002 * RATE))
    out[START : START + len(ramp)] *= ramp[:, None]
    return out


def span(audio):
    power = [np.mean(audio[start : start + LENGTH].astype(float) ** 2) for start in (0, START)]
    require(min(power) > 0 and np.isfinite(power).all(), "Silent strike")
    return float(10 * np.log10(power[1] / power[0]))


def sessions(parent, start):
    return [parent / f"j{start + i}" for i in range(4)]


def setup(weak, destination, start):
    folders = sessions(destination, start)
    require(all(not f.exists() for f in folders), "Choose four unused numbers")
    groups, libs, fingerprints = measure.sources(weak)
    items = {row["id"]: (file, events, row) for group in groups.values() for file, events, row in group}
    selection = list(choose([d[2] for d in items.values()]))
    require(
        len(selection) == 14 and len({r["id"] for _, _, notes in selection for r in notes}) == 28,
        "Incomplete or repeated pair",
    )
    tools = {
        Path(p).relative_to(ledger.ROOT).as_posix(): ledger.digest(p)
        for p in (
            PLAN,
            __file__,
            pilot.__file__,
            ear.__file__,
            measure.__file__,
            listen_pairs.__file__,
            present.__file__,
            Path(present.__file__).with_name("SESSION.md"),
        )
    }
    for folder in folders:
        folder.mkdir(parents=True)
        ear.build(
            folder / "screen",
            "screen",
            pilot.FMT,
            [{"kind": "screen", "stratum": task} for task in ear.SCREEN["tasks"]],
            {},
        )
    source_digests = {}
    for arm, group in zip(NAMES, (folders[:2], folders[2:]), strict=True):
        engine = Batch(libs[arm], backend="avx2")
        first, second = group
        originals = first / "private"
        originals.mkdir()
        entries = []
        for j, (kind, label, notes) in enumerate(selection):
            unit = f"{notes[0]['set']}-{notes[0]['key']}"
            entry = {"unit": unit, "kind": kind, "stratum": label}
            for side in ("real", "synth") if kind == "target" else ("real",):
                tiles = []
                for r in notes:
                    file, events, _ = items[r["id"]]
                    if side == "real":
                        require(ledger.digest(file) == r["sha"], "Recording changed")
                        rate, x = observations.fs.read(file, seconds=3)
                        origin = r["real"]["start"]
                    else:
                        x = measure.waveform(engine, events, r[arm], r["t"])
                        rate, origin = RATE, r[arm]["start"]
                    tiles.append(piece(x, rate, origin))
                path = originals / f"{side}-{j}.wav"
                wavfile.write(path, RATE, concatenate(*tiles))
                if side == "real":
                    require(
                        source_digests.setdefault(unit, ledger.digest(path)) == ledger.digest(path),
                        "Recording or cut differs by version",
                    )
                entry.update({side: str(path.resolve()), side + "_start": 0.0})
            entries.append(entry)
        info = {
            "study": "R44d",
            "scripts": tools,
            "engine": fingerprints["models"][arm],
            "arm": arm,
            "observed": fingerprints["input"]["rows"],
            "sets": fingerprints["signals"],
        }
        ear.build(first / "task", "pilot", pilot.FMT, entries, info)
        pilot.reverse(first / "task", second / "task")
    for folder in folders:
        print(folder, flush=True)
    validate(folders)


def validate(folders):
    """Check both orderings without printing, exporting or grading any key."""
    records = {}
    for arm, (left, right) in zip(NAMES, (folders[:2], folders[2:]), strict=True):
        outputs = {}
        for slot, folder in enumerate((left, right)):
            task = folder / "task"
            keyfile = task / "private/key.json"
            meta = read(task / "commitment.json")
            require(meta["key"] == ledger.digest(keyfile), "Key changed")
            key = read(keyfile)
            require(
                key["mode"] == "pilot" and key["format"] == pilot.FMT and len(key["trials"]) == 14,
                "Not a complete development pair",
            )
            if not slot:
                require(key["provenance"]["arm"] == arm, "Wrong version")
            else:
                require(
                    key["provenance"]["reversed_commitment"] == ledger.digest(left / "task/commitment.json"),
                    "New order without matching key",
                )
            for label, row in key["trials"].items():
                unit = row["unit"]
                path = task / "public" / (label + ".wav")
                require(ledger.digest(path) == row["audio_sha256"], "Changed stimulus")
                pcm = listen_pairs.stimulus(task, label)
                if slot:
                    require(outputs.pop(unit)[::-1] == pcm, "Second order differs")
                    continue
                outputs[unit] = pcm
                if row["kind"] == "positive":
                    continue
                data = pcm if row["correct"] == "A" else pcm[::-1]
                entry = records.setdefault(unit, {})
                for side, chunk in zip(("real", "synth"), data, strict=True):
                    source = Path(row[side])
                    require(ledger.digest(source) == row[side + "_sha256"], "Cut changed")
                    prior = ear.normalized(ear.read_clip(source, 0.0, pilot.FMT)[0], pilot.FMT)
                    rendered = np.frombuffer(chunk, dtype="<i2").reshape(-1, 2)
                    require(np.max(abs(rendered.astype(int))) <= 30000, "Clipped pair")
                    delta = span(rendered) - span(prior)
                    require(abs(delta) <= 0.10, "Weak/strong contrast lost in quantization")
                    name = "real" if side == "real" else arm
                    before = entry.setdefault(name, {"input": row[side + "_sha256"], "span": span(prior)})
                    require(before["input"] == row[side + "_sha256"], "Changed real audio")
                    before[arm + "_quantization_db"] = delta
        require(not outputs, "Incomplete reversal")
    require(len(records) == 12 and all(set(v) == {"real", *NAMES} for v in records.values()), "Missing targets")
    return records


def freeze(folders):
    """Commit every response before any scoring. A partial set must be retained as an incomplete run."""
    payload = {}
    sessions_used = set()
    for folder in folders:
        current = {}
        for block, size in (("screen", 4), ("task", 14)):
            path = folder / block / "responses.csv"
            answers = ear.rows(path, ear.FIELDS)
            labels = {f"{i:03d}" for i in range(1, size + 1)}
            require(len(answers) == size and {r["trial"] for r in answers} == labels, "Trial coverage")
            comments = [r["comment"].strip() for r in answers]
            require(
                all(comments) and all(r["choice"] in ("A", "B") for r in answers), "Missing direct response"
            )
            for r in answers:
                require(
                    r["session"] and current.setdefault("session", r["session"]) == r["session"], "Session ID"
                )
            current[block] = ledger.digest(path)
        current["receipts"] = present.verify(folder)
        payload[folder.name] = current
        sessions_used.add(current["session"])
    require(len(sessions_used) == 4, "Session reuse")
    return payload


def analyze(folders):
    locked = freeze(folders)
    require(locked == read(folders[0] / "all-locked.json"), "Answers changed after commitment")
    inputs = validate(folders)
    records = {}
    for name, pair in zip(NAMES, (folders[:2], folders[2:]), strict=True):
        archive = listen_pairs.archive(*pair)
        records[name] = archive
        for session in archive["sessions"]:
            screen = session["screen"]["scores"]["observed"]["hits"]
            positive = session["task"]["scores"]["positive"]["hits"]
            session["checks_met"] = (screen, positive) == (4, 2)
    require(locked == freeze(folders), "Answers changed during scoring")
    return {
        "study": "R44d",
        "type": "paired development pilot only",
        "checks": locked,
        "stimulus": inputs,
        "arms": records,
        "script": ledger.digest(__file__),
        "plan": ledger.digest(PLAN),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("create", "validate", "freeze", "score", "verify"))
    parser.add_argument("parent", type=Path)
    parser.add_argument("start", type=int)
    parser.add_argument("--weak", type=Path)
    args = parser.parse_args()
    folders = sessions(args.parent, args.start)
    if args.action == "create":
        require(args.weak is not None, "Provide the verified weak-strike trial")
        setup(args.weak, args.parent, args.start)
    elif args.action == "validate":
        print(len(validate(folders)), "units. No scoring.")
    elif args.action == "freeze":
        ledger.write_new(folders[0] / "all-locked.json", freeze(folders))
    else:
        data = analyze(folders)
        to = folders[0] / "pilot.json"
        if args.action == "score":
            ledger.write_new(to, data)
        else:
            require(data == json.loads(to.read_bytes()), "Report differs")
        print({k: v["comparison"] for k, v in data["arms"].items()})
