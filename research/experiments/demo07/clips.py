"""Continuous renders and score-relative excerpts for DEMO07, all ranges half open."""

import bisect
import json
import math
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, sosfilt

from research.experiments.listening.booth import require
from research.framework import provenance as p

sys.path.insert(0, str(p.ROOT / "research/tools"))
import moonlight_review as mr

BASE = Path("artifacts/demo07")
SIGNAL = Path("artifacts/architecture/p31/win-signal")
OLD = Path("dist/0.6.0/Atelier")
MOON = "moonlight-iii"
ARTISTS = ("pulse", "arc", "clarity")
# Printed numbers for the finale. 0.xx is not used. Negative pairs mark the repeat.
MOON_CUTS = [
    *mr.CLIPS[:4],
    (-2, -6),
    (-49, -53),
    *mr.CLIPS[4:6],
    (103, 107),
    (117, 121),
    (144, 148),
    *mr.CLIPS[6:10],
    (191, 195),
    mr.CLIPS[-1],
]
CUTS = {
    MOON: MOON_CUTS,
    "echo": [(1, 4), (10, 13), (13, 17), (18, 21), (22, 25)],
    "platform": [(1, 3), (8, 10), (10, 12), (13, 15), (16, 17)],
    "prism": [(1, 3), (4, 7), (8, 11), (11, 13), (15, 17)],
    "spindle": [(1, 5), (9, 13), (13, 17), (17, 21), (21, 25)],
    "steps": [(1, 3), (3, 5), (5, 7), (7, 9)],
    "tide": [(1, 4), (5, 8), (13, 16), (16, 19), (22, 25)],
    "touch": [(1, 2), (2, 3.25), (3.25, 3.95)],
    "tram": [(1, 5), (7, 9), (13, 17), (17, 21), (22, 25)],
}


def paths(song, performer):
    if performer == "old":
        return OLD / "examples" / (song + ".piano"), OLD / "Recordings" / (song + ".wav")
    if performer == "base":
        return BASE / "original" / (song + ".piano"), SIGNAL / (song + ".wav")
    if performer in ARTISTS and song == MOON:
        return BASE / "fromsrc" / (performer + ".piano"), BASE / "b2" / "moon" / (performer + ".wav")
    require(song != MOON and performer == "take", "Unknown edition")
    return BASE / "editions" / "examples" / (song + ".piano"), BASE / "b2" / "works" / (song + ".wav")


def bar_clock(path, finale):
    if finale:
        tick = mr.tempo_map(path)
        return lambda bar: tick(4 * (-bar - 1 + 64) if bar < 0 else mr.beat(bar))
    tempo = {0.0: 120.0}
    step = 4.0
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        t = line.split()
        if not t:
            continue
        require(t[0] != "speed", "Unexpected tempo scale")
        if t[0] == "meter":
            a, b = t[1].split("/")
            step = 4 * int(a) / int(b)
        if t[0] == "tempo":
            if ":" in t[1]:
                a, b = t[1].split(":")
                pos = (int(a) - 1) * step + float(b) - 1
            else:
                pos = float(t[1])
            tempo[pos] = float(t[2])
    changes = sorted(tempo)

    def at(bar):
        end = (bar - 1) * step
        i = bisect.bisect_right(changes, end)
        return sum((b - a) * 60 / tempo[a] for a, b in zip(changes[:i], changes[1:i] + [end], strict=True))

    return at


class Take:
    def __init__(self, song, version):
        self.song, self.version = song, version
        score, self.wave = paths(song, version)
        self.at = bar_clock(score, song == MOON)
        info = sf.info(self.wave)
        require((info.samplerate, info.channels, info.subtype) == (48000, 2, "PCM_24"), "Format")
        self.end = info.frames / 48000
        self.record = {"score": p.digest(score), "wav": p.digest(self.wave), "frames": info.frames}
        if version == "base":
            s = json.loads((SIGNAL / "snapshot.json").read_bytes())
            e = next(e for e in s["examples"] if e["score"] == score.name)
            require(
                [self.record[k] for k in ("score", "wav", "frames")] == [e["input"], e["wav"], e["frames"]],
                "Changed baseline",
            )
        power = 0.0
        peak = 0.0
        state = np.zeros((len(mr.K), 2, 2))
        for chunk in sf.blocks(self.wave, blocksize=96000):
            y, state = sosfilt(mr.K, chunk, axis=0, zi=state)
            power += np.sum(y * y)
            peak = max(peak, float(abs(chunk).max()))
        self.k = math.sqrt(power / (info.frames * 2))
        self.peak = peak
        require(0 < peak < 1 and math.isfinite(self.k) and self.k > 0, "Invalid master")
        self.record.update(peak=peak, k_rms=self.k)

    def bounds(self, bars, tail=1.0):
        first, stop = bars
        a = max(0.0, self.at(first) - 0.08)
        b = self.at(stop) - 0.035
        if bars == CUTS[self.song][-1]:
            b = self.end - 4 + tail
        require(0 <= a < b <= self.end, (self.song, bars, a, b))
        return a, b

    def cut(self, bars, tail=1.0):
        a, b = self.bounds(bars, tail)
        data = mr.read(self.wave, a, b)
        if a > 0:
            data[:720] *= np.linspace(0, 1, 720)[:, None]
        data[-1920:] *= np.linspace(1, 0, 1920)[:, None]
        return data


def for_ears(takes, bars):
    # One factor per continuous master, same target within the whole piece.
    target = min(0.08, min(t.k / t.peak for t in takes) * 0.78)
    for t in takes:
        x = resample_poly(t.cut(bars).mean(axis=1), 1, 2)
        a = x * target / t.k
        require(np.max(np.abs(a)) < 1 and len(a) <= 290000, "Audition range")
        yield np.rint(a * 32767).astype("<i2")
