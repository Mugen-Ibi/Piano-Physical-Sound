"""Pair equal-length actual performances with one common gain."""

import json
import random
import sys
import wave
from pathlib import Path

import numpy as np


def clip(file, center):
    with wave.open(str(file), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 3)
        w.setpos(round((center - 1.65) * 48000))
        data = w.readframes(144000)
        raw = np.frombuffer(data, np.uint8).reshape(-1, 3)
        y = (
            raw[:, 0].astype(np.int32)
            + (raw[:, 1].astype(np.int32) << 8)
            + (raw[:, 2].astype(np.int8).astype(np.int32) << 16)
        )
        y = y.reshape(-1, 2).astype(float) / 8388608
        y[:1200] *= np.linspace(0, 1, 1200)[:, None]
        y[-1680:] *= np.linspace(1, 0, 1680)[:, None]
        return y


def order(old, new, name, seed):
    cues = [
        (21, 30.4),
        (72, 197.867),
        (76, 204.341),
        (79, 208.380),
        (80, 210.944),
        (168, 348.091),
        (171, 353.136),
        (190, 392.654),
        (76, 204.341),
        (168, 348.091),
    ]
    rng = random.Random(seed)
    sequence = list(range(len(cues)))
    rng.shuffle(sequence)
    rev = [0, 1] * 5
    rng.shuffle(rev)
    name.mkdir(parents=True)
    key = []
    for n, i in enumerate(sequence):
        m, t = cues[i]
        a = clip(old, t)
        b = clip(new, t)
        if i == 8:
            b = a
        if i == 9:
            b = a.copy()
            b[6000:] += 0.45 * a[:-6000]
            b[-1680:] *= np.linspace(1, 0, 1680)[:, None]
        g = 0.75 / max(np.max(abs(a)), np.max(abs(b)))
        key.append(
            {
                "bar": m,
                "time": t,
                "kind": "same" if i == 8 else "echo" if i == 9 else "pair",
                "alternative": "AB"[1 - rev[n]],
            }
        )
        for j in (0, 1):
            y = (a, b)[j ^ rev[n]]
            with wave.open(str(name / f"{n + 1:02}{'AB'[j]}.wav"), "wb") as f:
                f.setparams((2, 2, 48000, 0, "NONE", ""))
                f.writeframes(np.rint(g * y * 32767).astype("<i2").tobytes())
    name.with_suffix(".json").write_text(json.dumps(key, indent=1), encoding="utf8")


if __name__ == "__main__":
    order(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), int(sys.argv[4]))
