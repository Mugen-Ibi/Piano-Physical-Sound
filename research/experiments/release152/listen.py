"""R155 independent short release discrimination, no changes to the pitch or attack."""

import json
import random
import sys
import wave
from pathlib import Path

import numpy as np
from probe import db, run
from scipy.signal import lfilter


def single(k, v, t, d, rv):
    return [(round(t * 48), 1, k, v), (round((t + d) * 48), 2, k, rv)]


def series(i, rv):
    # 0..7 single / multi without pedal, 8..11 are controls. First two thirds no pedal.
    e = []
    if i < 4:
        k, v, hold = [(42, 76, 245), (59, 82, 305), (70, 74, 280), (80, 92, 210)][i]
        e += single(k, v, 35, hold, rv)
    elif i == 4:
        for k, v in zip((60, 64, 67), (42, 42, 91)):
            e += single(k, v, 35, 240, rv)
    elif i == 5:
        for k, t in zip((53, 60, 65), (35, 260, 485)):
            e += single(k, 77, t, 125, rv)
    elif i == 6:
        for t in (35, 264, 493):
            e += single(65, 75, t, 125, rv)
    elif i == 7:
        for j, (k, v) in enumerate(zip((60, 64, 67, 72), (83, 71, 68, 82))):
            e += single(k, v, 35 + j * 27, 260 - j * 27, rv)
    elif i == 8:
        e += [(0, 3, 64, 48)] + single(60, 90, 35, 250, rv)
    elif i == 9:
        e += [(0, 3, 64, 127)] + single(60, 90, 35, 250, rv)
    elif i == 10:
        e += single(96, 80, 35, 280, rv)
    elif i == 11:
        e += single(60, 90, 35, 200 if rv == 0 else 485, 0)
    return sorted(e, key=lambda a: a[0])


def power(x):
    y = lfilter(
        [1.53512485958697, -2.69169618940638, 1.19839281085285],
        [1, -1.69065929318241, 0.73248077421585],
        x,
        axis=0,
    )
    y = lfilter([1, -2, 1], [1, -1.99004745483398, 0.99007225036621], y, axis=0)
    return db(y)


def sequence(mod, name, seed):
    rng = random.Random(seed)
    target = mod / name
    target.mkdir(parents=True)
    n = 42528
    order = list(range(12))
    rng.shuffle(order)
    answers = []
    for ni, i in enumerate(order):
        pair = [run(series(i, j), n) for j in (0, 1)]
        p = [power(x) for x in pair]
        fade = np.linspace(1, 0, 1440) ** 2
        sigs = []
        for x, z in zip(pair, p):
            y = x * 10 ** ((min(p) - z) / 20)
            y[-1440:] *= fade[:, None]
            sigs.append(np.vstack((y, np.zeros((48000 - n, 2)))))
        g = 0.85 / max(np.max(abs(x)) for x in sigs)
        d = rng.randrange(2)
        q = rng.randrange(2)
        abc = [sigs[b ^ d] for b in (0, 1, q)]
        answers.append(
            {
                "idx": ni + 1,
                "condition": i,
                "first": ["ordinary", "slow"][d],
                "answer": "AB"[q],
                "delta": p[1] - p[0],
                "residual": db(pair[1] - pair[0]),
                "rel": db(pair[1] - pair[0]) - db(pair[0]),
            }
        )
        with wave.open(str(target / f"{ni + 1:02}.wav"), "wb") as out:
            out.setparams((2, 2, 48000, 0, "NONE", ""))
            out.writeframes(
                np.rint(np.concatenate(abc) * 32767 * g).astype("<i2").tobytes()
            )
    (mod / (name + ".json")).write_text(json.dumps(answers, indent=1))


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    sequence(dest, "one", 1600298)
    sequence(dest, "two", 9137204)
