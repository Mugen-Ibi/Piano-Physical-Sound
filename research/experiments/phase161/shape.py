"""R161. Study the time envelope, using only the R107 development split."""

import argparse
import csv
from pathlib import Path

import numpy as np
from scipy.signal import fftconvolve

from research.experiments.route107 import initial, simulate
from research.experiments.speed111.speed import data


def clock(x, rate, hz):
    pad = round(0.010 * rate)
    y = initial.filter_tone(np.pad(x, ((pad, 0), (0, 0))), rate)
    a, b = initial.align(y, rate, hz)
    return y, {"H1": a, "early": a - round(0.002 * rate), "late": a + round(0.002 * rate), "peak": b}, pad


def demod(x, rate, duration, frequency):
    length = round(rate * duration * 0.001)
    win = np.hanning(length)
    filt = win * np.exp(-2j * np.pi * frequency * np.arange(length) / rate)
    r = fftconvolve(x, filt[:, None], mode="same", axes=0) / win.sum()
    return np.sum(np.abs(r) ** 2, axis=1)


def envelope(y, rate, clocks, f, pad, kind):
    lo = min(clocks.values()) - round(0.006 * rate)
    hi = max(clocks.values()) + round(0.035 * rate)
    if lo < 0 or hi > len(y) or hi - lo > 0.25 * rate:
        raise ValueError((kind, lo, hi, rate, clocks))
    z = y[lo:hi]
    times = np.arange(0, 25, 0.25)
    tt = np.rint(times * rate / 1000).astype(int)
    h1 = demod(z, rate, 4, f)
    for ms in (4, 6, 8):
        knock = demod(z, rate, ms, 969)
        for align, frame in clocks.items():
            idx = frame - lo + tt
            k = knock[idx]
            h = h1[idx]
            db = initial.db
            front, center, last = [
                db(k[(a <= times) & (times < b)].mean()) for a, b in ((0, 6), (7, 11), (14, 20))
            ]
            window = (times >= 5) & (times <= 14)
            floor = times[window][np.argmin(k[window])]
            yield {
                "kind": kind,
                "clock": align,
                "win": ms,
                "depth": (front + last) * 0.5 - center,
                "left": front - center,
                "right": last - center,
                "minimum": floor,
                "band_to_h": db(np.mean(k)) - db(np.mean(h)),
                "peak_ms": times[np.argmax(k)],
                "peak_shift_ms": times[np.argmax(k)] - times[np.argmax(h)],
                "midweight": (k @ times) / k.sum(),
                "lead_ms": (frame - pad) * 1000 / rate,
            }


def generate(root, reference, path):
    rows, bank = data(reference, root)
    emitted = []
    for name, k, v, p, expected in rows:
        # Primary strong dynamics plus the earlier low-velocity controls.
        if name == "BiVib" and v not in (34, 45, 56, 100, 111):
            continue
        if expected and simulate.field.sha(p) != expected:
            raise ValueError("unexpected dev file")
        hz = 440 * 2 ** ((k - 69) / 12)
        rate, x = simulate.field.read(p)
        y, clocks, pad = clock(x, rate, hz)
        samples = list(envelope(y, rate, clocks, hz, pad, "mic"))
        j, without = bank[k, v]
        y, clocks, pad = clock(j, 48000, hz)
        clocks["launch"] = pad
        samples += list(envelope(y, 48000, clocks, hz, pad, "J"))
        y1 = initial.filter_tone(np.pad(without, ((pad, 0), (0, 0))), 48000)
        samples += list(envelope(y1, 48000, clocks, hz, pad, "minus"))
        samples += list(envelope(y - y1, 48000, clocks, hz, pad, "radiated"))
        for m in samples:
            emitted.append(dict(source=name, k=k, v=v, **m))
    with open(path, "x", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=emitted[0])
        writer.writeheader()
        writer.writerows(emitted)
    return emitted


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("reference", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--root", type=Path, default=Path.cwd())
    args = p.parse_args()
    print("records", len(generate(args.root, args.reference, args.output)))
