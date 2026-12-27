"""Run the three registered probes with independent, unabridged score histories."""

import argparse
import hashlib
import json
import math
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from research.framework import pcm
from research.framework import provenance as p
from research.framework.native import Engine, Event, Library
from research.framework.render import frame_at, schedule

from . import check, trace
from .model import SUITE
from .trace import RATE, Window, require

CLI_HASH = "f03f945983d43b41ffc401c2259e29d640d867bf35f6f0b2cbd496241404e7cf"
SCORE_HASH = "7dc3740c30fa3c390bca85ce04cc2760aa67dce6c0a20abf054b6a4e570247b5"
# Independently calculated from the linked score loader and the unrounded double times.
EVENT_HASH = "402965872481a92a896fe8c299432dc402ef294d4afdc8b1c80f74ab91f4349d"
STUDY = "R60a"
CASES = {
    "weak": (305.83, (30, 33, 38, 42, 57)),
    "arp1": (352.77, (31, 34, 37, 40, 43)),
    "arp2": (356.71, (30, 33, 36, 39, 42)),
}
CONDITIONS = ("baseline", "foot", "wire", "both", "half", "shut")
KIT = Path("dist/0.7.0-beta.1/Atelier")


def events(folder):
    cli = folder / "atelier.exe"
    score = folder / "examples/moonlight-iii.piano"
    require(p.digest(cli) == CLI_HASH and p.digest(score) == SCORE_HASH, "Score or compiler changed")
    text = subprocess.check_output([cli, "events", score])
    rows = [[frame_at(t), kind, k, v] for t, kind, k, v in map(json.loads, text.splitlines())]
    require(
        len(rows) == 38630
        and hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest() == EVENT_HASH,
        "Frame drift",
    )
    return [Event(f, (2, 1, 3)[kind], k, v) for f, kind, k, v in rows]


@dataclass(frozen=True)
class Case:
    name: str
    start: int
    next_key: int
    attacks: tuple[int, ...]
    window: Window

    @classmethod
    def create(cls, name, sequence):
        first, keys = CASES[name]
        at = frame_at(first)

        def find(kind, key, since):
            return next(e.frame for e in sequence if e.frame > since and e.kind == kind and e.number == key)

        i = find(1, keys[0], at)
        j = find(1, keys[4] if name == "weak" else keys[0], i + RATE // 2)
        require(i - at < 0.02 * RATE and 0.6 * RATE < j - i < 0.7 * RATE, "Wrong anchor")
        drop = i if name == "weak" else find(2, keys[0], i)
        stop = j + 2400 if name == "weak" else j
        targets = (j,) if name == "weak" else tuple(find(1, k, j) for k in keys[1:])
        require(list(targets) == sorted(targets) and targets[-1] - j < 0.25 * RATE, "Wrong arpeggio")
        win = Window((math.floor(first) - 5) * RATE, (math.floor(first) + 3) * RATE, i + 2400, drop, stop, keys)
        return cls(name, i, j, targets, win)

    def sequence(self, original, name):
        selected = [e for e in original if e.frame < self.window.stop]
        if name not in ("half", "shut"):
            return selected
        cap = 64 if name == "half" else 0
        return [
            Event.cc(e.frame, 64, min(cap, e.value))
            if e.frame >= self.start and e.kind == 3 and e.number == 64
            else e
            for e in selected
        ]


def hash_array(x):
    return hashlib.sha256(memoryview(x).cast("B")).hexdigest()


def source_render(lib, cases, seq, kit):
    count = max(t.window.stop for t in cases)
    with Engine(lib) as engine:
        engine.reset()
        wave = schedule(engine, count, [e for e in seq if e.frame < count])
        config = engine.state()
    record = kit / "Recordings/moonlight-iii.wav"
    ids = (kit / "SHA256SUMS.txt").read_text(encoding="utf8").splitlines()
    require(p.digest(record) + "  Recordings/moonlight-iii.wav" in ids, "Untracked master")
    with sf.SoundFile(record) as f:
        require(f.samplerate == RATE and f.subtype == "PCM_24" and f.channels == 2, "Master format")
        source = f.read(count, dtype="int32") >> 8
    result = pcm.quantize(wave)
    mismatch = int(np.count_nonzero(source != result))
    require(mismatch == 0, f"Control differs from shipped PCM at {mismatch} samples")
    return wave, {
        "frames": count,
        "raw": hash_array(wave),
        "pcm": hash_array(source),
        "reference": p.digest(record),
        "config": config,
    }


def one(lib, trial, name, seq, control, target):
    w = trial.window
    row = target / trial.name / name
    row.mkdir(parents=True)
    t0 = time.monotonic()
    data = trace.capture(lib, trial.sequence(seq, name), w, name if name in trace.LEVELS else "baseline")
    earliest = {
        "foot": w.drop,
        "wire": w.wash,
        "both": min(w.drop, w.wash),
        "half": trial.start,
        "shut": trial.start,
    }.get(name, w.stop)
    if trial.name == "weak" and name == "foot":
        earliest = w.stop
    require(np.array_equal(data.wave[:earliest], control[:earliest]), f"Prefix drift {trial.name} {name}")
    wave = np.ascontiguousarray(data.wave[w.start :])
    require(np.array_equal(wave, data.before) or np.max(np.abs(data.before)) >= 0.68, "Unexpected limiter")
    for name0, x in [("courses", data.channels), ("mix", data.mix), ("signal", wave)]:
        with (row / (name0 + ".npy")).open("xb") as f:
            np.save(f, x, allow_pickle=False)
    record = {
        "time_s": round(time.monotonic() - t0, 3),
        "intervention": name,
        "identical_frames": earliest,
        "full": hash_array(data.wave),
        "mix": hash_array(data.mix),
        "signal": hash_array(wave),
        "courses": [hash_array(c) for c in data.channels],
        "rail": hash_array(data.mix[:, trace.RAIL].copy()),
        "frames": len(wave),
        "events": len(trial.sequence(seq, name)),
    }
    p.write_new(row / "record.json", record)
    print(row, record["time_s"], record["signal"][:12], flush=True)
    return record


def run(root, out, kit, workers):
    out.mkdir(parents=True)
    files, tags = SUITE.instruments(root / "engines")
    a, b = Library(files["control"]), Library(files["capture"])
    seq = events(kit)
    cases = [Case.create(s, seq) for s in CASES]
    start = p.source_identity()
    require(start["modified"] == "", "Commit the study first")
    manifest = {
        "study": STUDY,
        "start": p.timestamp(),
        "engine": tags,
        "cli": CLI_HASH,
        "score": SCORE_HASH,
        "events": EVENT_HASH,
        "settings": {"rate": RATE, "workers": workers, "loss": trace.LOSS},
        "cases": [asdict(r) for r in cases],
        "source": start,
    }
    p.write_new(out / "manifest.json", manifest)
    p.write_new(out / "synthetic.json", check.run(root))
    control, base = source_render(a, cases, seq, kit)
    p.write_new(out / "control.json", base)
    print(base, flush=True)
    results = {t.name: {} for t in cases}
    with ThreadPoolExecutor(workers) as pool:
        todo = [(c, n) for n in CONDITIONS for c in cases if not (c.name == "weak" and n == "both")]
        jobs = [pool.submit(one, b, c, n, seq, control, out) for c, n in todo]
        for (c, n), j in zip(todo, jobs, strict=True):
            result = results[c.name][n] = j.result()
            orig = results[c.name]["baseline"]
            if n not in ("half", "shut"):
                require(
                    orig["courses"][1:] == result["courses"][1:] and orig["rail"] == result["rail"],
                    "Intervention leaked",
                )
            if n == "foot" and c.name == "weak":
                require(orig["courses"] == result["courses"], "Held leakage")
    require(start["files"] == p.source_identity()["files"], "Source changed during rendering")
    p.write_new(
        out / "end.json",
        {"stop": p.timestamp(), "manifest": p.digest(out / "manifest.json"), "results": results},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--kit", type=Path, default=KIT)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    arg = parser.parse_args()
    run(arg.root, arg.out, arg.kit, arg.workers)
