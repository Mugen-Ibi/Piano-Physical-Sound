"""R116. Frozen challenges for a new high action, from the native engines."""
import argparse
import json
import random
import subprocess
from pathlib import Path

import numpy as np

from research.experiments.listening07.blind import pair, save, RATE
from research.experiments.preroll106.measure import load, frame, MOON
from research.framework.native import Engine, Event, NOTE_ON, NOTE_OFF, CONTROL
from research.framework.render import schedule


TIME = 3.05
N = frame(TIME)


def pattern(key, vs, stride=23500, gate=18000, soft=0):
    events = [Event.cc(0, 67, soft)]
    for i, v in enumerate(vs):
        t = 4800 + stride*i
        events += [Event.on(t, key, v), Event.off(t+gate, key)]
    return events


def tests():
    return {
        "fast88": pattern(88, [100]*11, 5500, 3900),
        "weak96": pattern(96, [34]*3),
        "hard104": pattern(104, [111]*3),
        "end108": pattern(108, [45, 78, 100]),
        "quiet91": pattern(91, [34, 45, 56]),
        "fast105": pattern(105, [116]*11, 5500, 3900),
        "shift97": pattern(97, [60, 83, 102], soft=127),
        "octaves": sorted(pattern(88, [45, 78, 111]) + pattern(100, [45, 78, 111]), key=lambda e: e.frame),
        "same": pattern(74, [102]*3),
        "control": pattern(96, [34]*3)
    }


def song(cli, name):
    if name == MOON:
        entries, _, _ = load(cli, name)
        events = [Event(pos, kind, number, value) for _, pos, kind, number, value in entries]
        starts = [76., 403.]
    else:
        path = Path("examples") / (name + ".piano")
        raw = subprocess.check_output([str(cli), "events", str(path)], timeout=15)
        events = [Event(frame(s), (NOTE_OFF, NOTE_ON, CONTROL)[kind], key, value)
                  for s, kind, key, value in (json.loads(row) for row in raw.splitlines())]
        # Pick the busiest high-key 3 s from the score, never the sound.
        upper = [(e.frame/RATE, e.value) for e in events if e.kind == NOTE_ON and e.number > 80]
        starts = [max(range(int(events[-1].frame/RATE) - 2),
                      key=lambda i: sum(v*v for t,v in upper if i+.05 <= t < i+3))]
    return events, starts


def render(lib, cli, alternate):
    result = {}
    with Engine(lib, RATE) as instrument:
        for name, events in tests().items():
            instrument.reset()
            if name == "control" and alternate:
                events = pattern(96, [111]*3)
            result[name] = schedule(instrument, N, events)
        for name in ["steps", "echo", MOON]:
            events, starts = song(cli, name)
            instrument.reset()
            end = frame(max(starts))+N
            track = schedule(instrument, end, [e for e in events if e.frame < end], chunk=2048)
            for t in starts:
                result[f"{name}@{t}"] = track[frame(t):frame(t)+N].copy()
    return result


def prepare(cli, first, second, destination, seeds):
    a, b = render(first, cli, False), render(second, cli, True)
    if not np.array_equal(a["same"], b["same"]):
        raise ValueError("lower register changed")
    destination.mkdir()
    for seat, seed in enumerate(seeds):
        rng = random.Random(seed)
        folder = destination / f"set{seat}"
        folder.mkdir()
        names = list(a)
        rng.shuffle(names)
        sides = [0, 1] * (len(names)//2)
        rng.shuffle(sides)
        table = {}
        for i, (key, side) in enumerate(zip(names, sides, strict=True), 1):
            x, y = a[key].astype(float), b[key].astype(float)
            (p, q), gains = pair(x, y)
            residual = np.mean((y-x)**2) / np.mean(x*x)
            same = np.array_equal(x,y)
            if same != (key == "same"):
                raise ValueError(f"invalid control or inactive challenge: {key}")
            streams = (p,q) if not side else (q,p)
            hashes = [save(folder/f"{i:02}{letter}.wav", signal) for signal, letter in zip(streams, "ab")]
            table[i] = dict(source=key, second="ab"[1-side], sha=hashes, gains=gains,
                            delta_db=None if same else 10*np.log10(residual))
        (destination/f"answer{seat}.json").write_text(json.dumps(table, indent=2),encoding="utf8")
        print(seat, "verified", len(table), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("cli","first","second","destination"):
        ap.add_argument(arg, type=Path)
    ap.add_argument("--seeds", nargs="+", required=True, type=int)
    args = ap.parse_args()
    prepare(args.cli, args.first, args.second, args.destination, args.seeds)
