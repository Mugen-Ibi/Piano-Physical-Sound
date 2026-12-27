"""R51a. Free-running peaks, damped residuals and spectral flux on the R48a recordings."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy import signal

from research.experiments.low50 import probe as low
from research.experiments.strike48 import listen as l

p, h, require = l.p, l.h, l.require
LEVELS = (-6, -9, -12)
EPS = 1e-20


def db(x):
    return 20 * np.log10(np.maximum(EPS, x))


def band(y, rate, note, harmonic=1):
    # Strongest spectral peak in the fundamental or second partial
    # neighbourhood of the first event. The centre is fixed for the entire take.
    a, _, key, _ = note
    n = round(a * rate)
    x = y[n : n + round(0.18 * rate)]
    f = 440 * 2 ** ((key - 69) / 12)
    lowf = int(f * harmonic * 0.95)
    highf = int(f * harmonic * 1.08) + 1
    spectrum = np.linalg.norm(np.fft.rfft(x * np.hanning(len(x))[:, None], rate, axis=0), axis=1)
    return lowf + int(spectrum[lowf:highf].argmax())


def components(x, rate, frequency, first):
    step = round(0.002 * rate)
    window = np.hanning(6 * step)
    z = x * np.exp(-2j * np.pi * frequency * np.arange(len(x))[:, None] / rate)
    coeff = signal.fftconvolve(z, window[:, None] / window.sum(), mode="same", axes=0)[::step]
    time = np.arange(len(coeff)) * step / rate
    before = np.stack([np.roll(coeff, k, axis=0) for k in range(4, 10)], axis=1).reshape(len(coeff), -1)
    train = (time > first + 0.035) & (time < first + 0.520)
    # 8 to 18 ms lag. Fit only within this first blow. Do not fit the later notes.
    matrix = np.linalg.lstsq(before[train], coeff[train], rcond=1e-3)[0]

    def norm(y):
        return np.linalg.norm(y, axis=1)

    return time, {
        "line": norm(coeff),
        "diff": norm(coeff - np.roll(coeff, 5, axis=0)),
        "residual": norm(coeff - before @ matrix),
    }


def flux(x, rate, key):
    # Independent of the sinusoidal predictor. Sum positive power increments
    # from 8 ms earlier inside bands around the first few partials.
    step = round(rate * 0.002)
    span = step * 8
    first = 440 * 2 ** ((key - 69) / 12)
    f, t, y = signal.stft(x.T, fs=rate, nperseg=span, noverlap=span - step, nfft=2 * span)
    p2 = np.sum(abs(y) ** 2, axis=0)
    masks = [abs(f - j * first) <= max(78, first * 0.05 * j) for j in range(1, 5) if j * first < 10500]
    power = np.stack([p2[m].sum(axis=0) for m in masks])
    delta = np.maximum(0, power - np.roll(power, 4, axis=1))
    return t, np.sqrt(delta.sum(axis=0))


def marks(t, levels, expected):
    # Local searches may miss a delayed event. Separately count peaks without
    # constraining their positions to the requested onsets.
    mid = (expected[1:] + expected[:-1]) * 0.5
    on, off = expected[0] - 0.120, expected[0] + 4.5

    def maximum(a, b):
        j = np.flatnonzero((t >= a) & (t < b))
        return int(j[levels[j].argmax()])

    local = [
        maximum(max(a, m - 0.14), min(b, m + 0.14))
        for a, m, b in zip(np.r_[on, mid], expected, np.r_[mid, off], strict=True)
    ]
    scale = np.median(levels[local[:3]])
    require(scale > EPS, "No usable early event")
    d = db(levels / scale)
    # Goal is to identify conspicuous changes, not to infer missing MIDI.
    peaks = signal.find_peaks(d, distance=26)[0]
    peaks = peaks[(t[peaks] >= on) & (t[peaks] < off)]
    counts = [int((d[peaks] >= level).sum()) for level in LEVELS]
    return {
        "early": float(db(scale)),
        "counts": counts,
        "background": float(d[maximum(0.11, 0.32)]),
        "late": float(np.median(d[local[-5:]])),
        "tail": float(d[maximum(expected[0] + 3.840, off)]),
        "maxima": [
            [round(1000 * (t[k] - expected[0])), round(float(d[k]), 2)]
            for k in peaks
            if d[k] >= min(LEVELS) - 12
        ],
        "level": d[local].round(3).tolist(),
        "lag": (1000 * (t[local] - expected)).round(2).tolist(),
    }


def one(y, rate, perf, shift):
    times = np.array([a for a, *_ in perf.notes]) + shift
    require(len(times) == 15 and times[0] + 4.5 < len(y) / rate, "Short signal")
    note = times[0], *perf.notes[0][1:]
    t, z = flux(y, rate, note[2])
    out = {"flux": marks(t, z, times)}
    for j in (1, 2):
        f = band(y, rate, note, j)
        t, parts = components(y, rate, f, times[0])
        out[str(j)] = {"frequency": f, **{k: marks(t, m, times) for k, m in parts.items()}}
    return out


def measure(root):
    require(p.digest(root / "done.json") == low.PIN, "R48a required")
    rows = l.sources(root)
    out = {}
    for r in rows:
        if r["style"] != "RE":
            continue
        perf, wav, _ = h.performance(r)
        rate, x = h.m.fs.read(wav, seconds=6)
        y = np.load(root / (r["id"] + ".npy"), allow_pickle=False)[: 6 * 48000].astype(float)
        a, b = r["offsets_ms"]
        out[l.name(r)] = {k: r[k] for k in ("midi", "real", "synth", "pedal", "flags", "offsets_ms")}
        out[l.name(r)].update(
            key=r["keys"][0],
            v=r["velocities"][0],
            recording=one(x, rate, perf, a * 0.001),
            model=one(y, 48000, perf, b * 0.001),
        )
    require(len(out) == 28 and sum(bool(q["flags"]) for q in out.values()) == 1, "Different panel")
    return out


def run(output):
    rows = measure(low.ROOT)
    data = {
        "id": "R51a",
        "origin": low.PIN,
        "conditions": LEVELS,
        "scripts": {Path(q).name: p.digest(q) for q in (__file__, l.__file__, h.__file__)},
        "environment": p.environment(),
        "data": rows,
    }
    buf = json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    if not output.exists():
        output.parent.mkdir(exist_ok=True, parents=True)
        with output.open("xb") as f:
            f.write(buf)
    require(output.read_bytes() == buf, "Changed output")
    print(p.digest(output))
    for name, r in rows.items():
        if r["key"] < 69 or r["flags"]:
            continue
        print(
            name,
            [
                (
                    s["1"]["frequency"],
                    s["1"]["residual"]["counts"],
                    round(s["1"]["residual"]["late"], 1),
                    round(s["flux"]["late"], 1),
                )
                for s in (r["recording"], r["model"])
            ],
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    run(parser.parse_args().out)
