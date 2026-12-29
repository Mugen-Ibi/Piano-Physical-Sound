"""R41m. Apply one adjacent binary32 brightness at one strike, then restore before advancing."""

from __future__ import annotations

import argparse
import json
import os
import struct
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.benchmarks.host import differences
from research.benchmarks.host.repeat import cases, play, report
from research.framework import native
from research.framework import provenance as ledger

require = cases.require
PLAN = ledger.ROOT / "docs/rd07/strike-sensitivity-plan.md"
PRIOR = "44013d6f0314a6ad6e6f1b9c6f2f79a2ddd691747c7cb6f53b8bc451b519fa9d"
GAPS = (
    192,
    224,
    240,
    248,
    252,
    255,
    256,
    257,
    258,
    259,
    260,
    264,
    272,
    275,
    280,
    288,
    320,
    384,
    512,
    720,
    960,
    1200,
    1600,
    1920,
    2400,
    2880,
    3360,
    3840,
    4800,
    7200,
    9600,
)
KEYS = (35, 53, 65, 86)
FOCUS = (1, 32, 64, 91, 111, 127)
LEVELS = report.LIMITS
F32 = struct.Struct("<f")
U32 = struct.Struct("<I")
VALUES = {d: F32.unpack(U32.pack(0x3F800000 + d))[0] for d in (-1, 0, 1)}


@dataclass(frozen=True)
class Setup:
    width: int
    key: int
    gap: int
    soft: int | None = None
    release: bool = False

    @property
    def frames(self):
        return self.gap * 127 + 2048

    @property
    def anchor(self):
        return self.gap == 257 and self.soft is None and not self.release

    def targets(self):
        return FOCUS if self.gap == 257 else (1, 64)


def designs():
    for width in (1, 2):
        for k in KEYS:
            yield Setup(width, k, 257)
        for shift in (0, 64, 127):
            yield Setup(width, 53, 257, shift)
        for gap in GAPS:
            if gap != 257:
                yield Setup(width, 53, gap)
        for gap in (4800, 9600):
            yield Setup(width, 53, gap, release=True)


def events(s, v, aim, step):
    # The self control also writes unity before and after every strike. Event
    # positions and counts cannot tell the self control from a perturbation.
    e = native.Event
    brightness = VALUES[step] if v == aim else 1.0
    soft = (13 * v) % 128 if s.soft is None else s.soft
    seq = [e.cc(0, 64, 127)] if v == 1 else []
    seq += [
        e.cc(0, 67, soft),
        e.parameter(0, "brightness", brightness),
        e.on(0, s.key, v),
        e.parameter(0, "brightness", 1.0),
    ]
    if s.release:
        seq.append(e.off(s.gap * 65 // 100, s.key))
    return seq


def render(lib, s, aim=0, step=0):
    require((aim == 0 and step == 0) or (1 <= aim <= 127 and step in (-1, 1)), "Invalid edit")
    target = "avx2" if s.width == 2 else "sse2"
    data = np.empty((s.frames, 2), dtype=np.float32)
    with native.Engine(lib, cases.RATE, target) as eng:
        initial = eng.parameters()
        require(initial["brightness"] == 1, "Default changed")
        pos = count = 0
        for v in range(1, 128):
            seq = events(s, v, aim, step)
            eng.process_into(data[pos : pos + s.gap], seq)
            pos += s.gap
            count += len(seq)
        seq = [native.Event.off(0, s.key), native.Event.cc(0, 64, 127)]
        count += len(seq)
        for _ in range(4):
            eng.process_into(data[pos : pos + 512], seq)
            pos += 512
            seq = []
        state = eng.state()
        require(
            eng.parameters() == initial
            and state["sample_rate"] == 48000
            and state["backend"] == target
            and pos == state["frames"] == len(data)
            and state["events"] == count,
            "State or restore",
        )
    require(np.isfinite(data).all(), "Bad output")
    return data, state


def capture_refs(root):
    parent = root / "j2"
    summary = parent / "report/summary.json"
    require(ledger.digest(summary) == PRIOR, "Different j2 report")
    d = play.load(summary)
    path = parent / "win/captures.bin"
    require(ledger.digest(path) == d["inputs"]["win"]["files"]["captures.bin"], "Original recording changed")
    lib, trace = play.source(root, "win")
    refs = {}
    with path.open("rb") as f:
        for case, blocks, _ in cases.capture(f, cases.sentinels(trace)):
            if case.group == "solo" and case.keys[0] in KEYS:
                refs[case.width, case.keys[0]] = sha256(b"".join(t[2] for t in blocks)).hexdigest()
    require(len(refs) == 8, "Missing reference")
    return lib, refs


def analyze(a, b, s, aim):
    offset = (aim - 1) * s.gap
    require(
        a.shape == b.shape == (s.frames, 2) and a[:offset].tobytes() == b[:offset].tobytes(), "Changed prefix"
    )
    x, y = a.astype("f8"), b.astype("f8")
    diff = np.abs(x - y)
    index, channel = map(int, np.unravel_index(diff.argmax(), diff.shape))
    starts = np.arange(128) * s.gap
    power = np.stack([np.add.reduceat(np.square(t).sum(axis=1), starts) for t in (x, y, diff)], axis=1)
    window = np.maximum.reduceat(diff.max(axis=1), starts)
    peak = float(diff[index, channel])
    require(np.isfinite(power).all() and peak == float(window.max()), "Inconsistent measurements")
    total = power.sum(axis=0)
    first = [int(np.argmax((diff > level).any(axis=1))) if peak > level else None for level in LEVELS]
    initial = float(window[aim - 1])
    return {
        "peak": peak,
        "frame": index if peak else None,
        "channel": channel if peak else None,
        "first_over": first,
        "strike_peak": initial,
        "growth": peak / initial if initial else None,
        "later": float(window[aim:].max()),
        "db": differences.ratio_db(total[2], (total[0] + total[1]) * 0.5),
        "peaks": window.tolist(),
        "squares": power.tolist(),
    }


def keydata(root):
    binary, refs = capture_refs(root)
    files = (
        __file__,
        PLAN,
        cases.__file__,
        play.__file__,
        differences.__file__,
        report.__file__,
        native.__file__,
    )
    return (
        {
            "inputs": {Path(k).resolve().relative_to(ledger.ROOT).as_posix(): ledger.digest(k) for k in files},
            "dll": ledger.digest(binary),
            "source": play.PARENT,
            "prior": PRIOR,
            "limits": list(LEVELS),
            "values": {str(k): v for k, v in VALUES.items()},
            "refs": {f"{w}/{k}": v for (w, k), v in refs.items()},
            "setups": [asdict(s) for s in designs()],
        },
        binary,
        refs,
    )


def audio_checks(root):
    inputs, program, refs = keydata(root)
    lib = native.Library(program)
    for s in designs():
        if s.anchor:
            a, state = render(lib, s)
            require(sha256(a).hexdigest() == refs[s.width, s.key], "Reference mismatch")
            print(s.width, s.key, sha256(a).hexdigest()[:16], state["events"])
    return inputs


def observations(lib, refs):
    for s in designs():
        data, state = render(lib, s)
        baseline = sha256(data).hexdigest()
        if s.anchor:
            require(baseline == refs[s.width, s.key], "Reference mismatch")
        other, control = render(lib, s)
        require(baseline == sha256(other).hexdigest() and control == state, "Self mismatch")
        for aim in s.targets():
            for step in (-1, 1):
                b, changed = render(lib, s, aim, step)
                require(state == changed, "Public state changed")
                yield {
                    "setup": asdict(s),
                    "state": state,
                    "baseline": baseline,
                    "strike": aim,
                    "step": step,
                    "wave": sha256(b).hexdigest(),
                    **analyze(data, b, s, aim),
                }


def compact(row):
    return {k: v for k, v in row.items() if k not in ("peaks", "squares", "state", "wave", "baseline")}


def aggregate(rows):
    require(len(rows) == sum(2 * len(s.targets()) for s in designs()), "Coverage")

    def pool(pop):
        return {
            "count": len(pop),
            "same": sum(r["peak"] == 0 for r in pop),
            "silent_first": sum(r["strike_peak"] == 0 for r in pop),
            "over": [sum(r["peak"] > x for r in pop) for x in LEVELS],
            "worst": compact(max(pop, key=lambda r: r["peak"])),
        }

    groups = {}
    for w in (1, 2):
        base = [r for r in rows if r["setup"]["width"] == w]
        for s in designs():
            if s.width != w:
                continue
            cell = [r for r in base if r["setup"] == asdict(s)]
            require(len(cell) == 2 * len(s.targets()) and len({r["baseline"] for r in cell}) == 1, "Cell size")
            key = f"{w}/{s.key}/{s.gap}/{s.soft}/{int(s.release)}"
            groups[key] = pool(cell)
    return {"all": pool(rows), "groups": groups}


def reproduce(root, out, verify):
    require(os.name == "nt", "Windows only")
    inputs, exe, refs = keydata(root)
    lib = native.Library(exe)
    start = out / "start.json"
    raw = out / "observations.jsonl"
    summary = out / "summary.json"
    if not verify:
        out.mkdir(parents=True)
        ledger.write_new(
            start,
            {
                "inputs": inputs,
                "host": ledger.environment(),
                "engine": lib.version_text,
                "time": ledger.timestamp(),
            },
        )
    require(
        play.load(start)["inputs"] == inputs and play.load(start)["engine"] == lib.version_text, "Setup changed"
    )
    rows = []
    with raw.open("rb" if verify else "xb") as f:
        for row in observations(lib, refs):
            encoded = (json.dumps(row, allow_nan=False, sort_keys=True, separators=(",", ":")) + "\n").encode()
            if verify:
                require(f.readline() == encoded, "Non-reproducible observation")
            else:
                f.write(encoded)
            rows.append(row)
        if verify:
            require(not f.read(1), "Extra data")
    require(keydata(root)[0] == inputs, "Inputs changed during observation")
    body = {"id": "R41m", "start": play.load(start), "cases": ledger.digest(raw), "results": aggregate(rows)}
    if verify:
        require(play.load(summary) == body, "Summary mismatch")
    else:
        ledger.write_new(summary, body)
    print(len(rows), body["cases"], ledger.digest(summary))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("check", "record", "verify"))
    p.add_argument("prior", type=Path)
    p.add_argument("folder", type=Path)
    args = p.parse_args()
    if args.action == "check":
        audio_checks(args.prior)
    else:
        reproduce(args.prior, args.folder, args.action == "verify")
