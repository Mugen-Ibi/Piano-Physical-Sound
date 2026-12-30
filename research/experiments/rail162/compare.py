"""R162. Compare the full PCM24 repertoire in common time and amplitude."""

import argparse
import json
import math
import wave
from pathlib import Path

import numpy as np


def decode(f):
    raw = f.readframes(48000)
    x = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
    return (
        (
            x[:, 0].astype(np.int32)
            + (x[:, 1].astype(np.int32) << 8)
            + (x[:, 2].astype(np.int8).astype(np.int32) << 16)
        ).astype(np.float64)
        / 8388608
    ).reshape(-1, 2)


def db(x):
    return 10 * math.log10(max(1.0e-30, float(x)))


def measure(a, b):
    with wave.open(str(a), "rb") as l, wave.open(str(b), "rb") as r:
        assert l.getparams() == r.getparams()
        assert (l.getnchannels(), l.getsampwidth(), l.getframerate()) == (2, 3, 48000)
        count = l.getnframes()
        total = np.zeros(3, np.float64)
        peak = 0.0
        p = 0
        blocks = []
        while p < count:
            x, y = decode(l), decode(r)
            d = x - y
            peak = max(peak, np.max(abs(d)))
            signals = np.stack([x, y, d])
            total += np.sum(signals**2, axis=(1, 2))
            pad = (-len(d)) % 960
            ss = np.pad(signals, ((0, 0), (0, pad), (0, 0)))
            blocks.append(np.mean(ss.reshape(3, -1, 960, 2) ** 2, axis=(2, 3)))
            p += len(x)
        rms = [db(z / (2 * count)) for z in total]
        windows = np.hstack(blocks)
        i = int(np.argmax(windows[2]))
        audible = windows[0] > 1e-6
        ratios = windows[2] / np.maximum(windows[0], 1e-6)
        j = int(np.argmax(np.where(audible, ratios, 0)))
        return {
            "frames": count,
            "old_dbfs": rms[0],
            "new_dbfs": rms[1],
            "change": rms[1] - rms[0],
            "residual": rms[2],
            "peak_error": db(peak * peak),
            "loudest20": db(windows[2, i]),
            "in20": db(windows[0, i]),
            "time": i * 0.02,
            "worst_relative": db(ratios[j]),
            "near": j * 0.02,
            "count60": int((windows[2] > 1e-6).sum()),
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    d = {}
    for a in sorted(args.before.glob("*.wav")):
        row = d[a.name] = measure(a, args.after / a.name)
        print(
            a.name,
            *(
                round(row[x], 5)
                for x in (
                    "change",
                    "residual",
                    "loudest20",
                    "in20",
                    "time",
                    "worst_relative",
                    "near",
                    "count60",
                )
            ),
            flush=True,
        )
    with args.out.open("x", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
