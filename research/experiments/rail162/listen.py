"""R162. Pairs near the highest absolute and relative changes, plus controls."""

import argparse
import json
import random
import wave
from pathlib import Path

import numpy as np


def excerpt(folder, name, t):
    n = 68064
    with wave.open(str(folder / (name + ".wav")), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 3)
        start = round((t - 0.52) * 48000)
        w.setpos(start)
        raw = w.readframes(n)
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
    out = (
        b[:, 0].astype("i4")
        + (b[:, 1].astype("i4") << 8)
        + (b[:, 2].astype("i1").astype("i4") << 16)
    )
    out = out.reshape(-1, 2).astype(np.float64) / 8388608
    out[:960] *= np.linspace(0, 1, 960)[:, None]
    out[-1680:] *= np.linspace(1, 0, 1680)[:, None]
    return out


def pairs(old, new, out, seed):
    trials = [
        ("moonlight-iii", 82.40),
        ("moonlight-iii", 388.72),
        ("tram", 22.8),
        ("prism", 22.52),
        ("echo", 13.28),
        ("spindle", 28.58),
        ("inside", 2.68),
        ("tide", 33.3),
        ("moonlight-iii", 82.40),
        ("tram", 22.8),
    ]
    rng = random.Random(seed)
    order = list(range(len(trials)))
    rng.shuffle(order)
    out.mkdir(parents=True)
    key = []
    for number, j in enumerate(order, 1):
        name, t = trials[j]
        a, b = (excerpt(f, name, t) for f in (old, new))
        probe = "comparison"
        if j == 8:
            b = a.copy()
            probe = "same"
        if j == 9:
            # A copy delayed by 100 ms. No external audio.
            b = a.copy()
            b[4800:] += a[:-4800] * 0.55
            b[-960:] *= np.linspace(1, 0, 960)[:, None]
            probe = "echo"
        rev = rng.randrange(2)
        key.append(
            {
                "number": number,
                "title": name,
                "time": t,
                "probe": probe,
                "second": "AB"[1 - rev],
            }
        )
        x, y = (b, a) if rev else (a, b)
        s = np.vstack([x, np.zeros((9600, 2)), y])
        s *= 0.78 / np.max(abs(s))
        with wave.open(str(out / f"{number:02}.wav"), "wb") as f:
            f.setparams((2, 2, 48000, 0, "NONE", ""))
            f.writeframes(np.rint(32767 * s).astype("<i2").tobytes())
    out.with_suffix(".json").write_text(json.dumps(key, indent=1))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for a in ("old", "new", "out"):
        p.add_argument(a, type=Path)
    p.add_argument("seed", type=int)
    a = p.parse_args()
    pairs(a.old, a.new, a.out, a.seed)
