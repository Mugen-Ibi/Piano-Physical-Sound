"""R160. Check all note-on/off, pedal and MIDI events and measure local changes."""

import csv
import json
import sys
import wave

import numpy as np


def events(p):
    with open(p, encoding="utf-8-sig") as f:
        return [json.loads(line) for line in f]


def note(p):
    return (
        12 * (int(p[-1]) + 1)
        + (0, 2, 4, 5, 7, 9, 11)["CDEFGAB".index(p[0])]
        + p.count("#")
        - p.count("b")
    )


def signal(audio):
    with wave.open(str(audio), "rb") as src:
        assert (
            src.getnframes(),
            src.getsampwidth(),
            src.getframerate(),
            src.getnchannels(),
        ) == (19899454, 3, 48000, 2)
        while data := src.readframes(48000):
            raw = np.frombuffer(data, np.uint8).reshape(-1, 3)
            v = (
                raw[:, 0].astype("i4")
                + (raw[:, 1].astype("i4") << 8)
                + (raw[:, 2].astype("i1").astype("i4") << 16)
            )
            yield v.reshape(-1, 2)


def db(energy):
    return 10 * np.log10(max(energy, 1.0e-30))


def mean(y):
    return db(np.mean((np.asarray(y, dtype=float) / 8388608) ** 2))


def compare(name, ref):
    a, b, c = (events(name + ext + ".json") for ext in ("-ref", "", "-midi"))
    assert len(a) == len(b) == len(c) == 32897
    diffs = [(m, n) for m, n in zip(a, b) if m != n]
    assert len(diffs) == len(plan) == 15
    for (u, v), r in zip(diffs, plan):
        assert (
            u[:3] == v[:3]
            and not u[1]
            and not u[3]
            and v[3] == int(r["lift"])
            and note(r["pitch"]) == v[2]
        )
        assert abs(u[0] - float(r["up_s"])) < 0.000005, (u, r)
    assert all(v[1:] == w[1:] for v, w in zip(b, c))
    error = max(abs(v[0] - w[0]) for v, w in zip(b, c))
    print(name, "MIDI", error * 1000, "ms", len(diffs))
    assert error < 0.0001
    off = [round(v[0] * 48000) for u, v in diffs]
    x = np.concatenate(list(signal(ref)))
    y = np.concatenate(list(signal(name + ".wav")))
    delta = y - x
    assert np.array_equal(x[: off[0] - 1], y[: off[0] - 1])
    overall = mean(delta)
    print(
        "full residual",
        overall,
        "change",
        mean(y) - mean(x),
        "peak delta",
        db((abs(delta).max() / 8388608) ** 2),
    )
    for r, t in zip(plan, off):
        idx = slice(t, t + 7200)
        residual = mean(delta[idx])
        print(
            r["m"],
            r["pitch"],
            r["up_s"],
            round(residual, 2),
            round(residual - mean(x[idx]), 2),
            round(mean(y[idx]) - mean(x[idx]), 3),
        )
    for t in off:
        delta[max(0, t - 1) : t + 48000 * 6] = 0
    print("max after 6s", abs(delta).max())


with open("cantabile.csv") as f:
    plan = list(csv.DictReader(f))
compare(sys.argv[1], sys.argv[2])
