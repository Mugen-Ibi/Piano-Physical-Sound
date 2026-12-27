"""R49f. Real-recording contrasts only. No correct label for any primary pair."""

import argparse
import random
import secrets
from math import gcd
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from research.experiments.listening import choice, proof
from research.experiments.strike48 import listen as l

h, p, st, require = l.h, l.p, l.st, l.require
RE = ((27, "M"), (45, "F"), (54, "P"), (84, "F"))
HOLD = (36, 51, 72, 96)
NO = ((24, "F", 111), (48, "M", 56), (57, "M", 67), (81, "F", 89))
PINS = {
    "artifacts/rd07/strike48/a1/rows.json": "a8439b5eb2b2b135493e65a80d7d933caad4c9f5d2692113c928ace921556756",
    "out/rd07/b1-freeze/field.json": "8dbed4f60455888b8cbb9a40f6770d4bdaeec57d7fb14a936e4454ffa03689ae",
}


def sources():
    require(all(p.digest(p.ROOT / f) == pin for f, pin in PINS.items()), "Changed archive")
    maps, field = (h.read(p.ROOT / f) for f in PINS)
    rows = {r["id"]: r for r in maps}
    b1 = {(r["key"], r["velocity"]): r for r in field["rows"]}

    def grand(key, velocity):
        row = b1[key, velocity]
        wav = p.ROOT / "build-rd-ref/bivib/open" / f"{key}-{velocity}.wav"
        require(p.digest(wav) == row["source"], "Changed B1")
        return wav, dict(source=row["source"], velocity=velocity, onset=row["ref_onset"])

    def upright(key, style, dynamic):
        row = rows[f"MAPS_ISOL_{style}_{dynamic}_S0_M{key}_ENSTDkCl"]
        require(not row["flags"] and not row["pedal"] and key % 3 == 0, "Expected unflagged dev S0")
        perf, wav, _ = h.performance(row)
        notes = perf.notes
        offset = row["offsets_ms"][0] / 1000
        for i in range(2 if style == "RE" else 1):
            start, end, k, v = notes[i]
            require(k == key and v == notes[0][3], "Different key or velocity")
            if style == "RE":
                require(0.25 < end - start < 0.40 and notes[i + 1][0] - start - offset > 0.56, "RE window")
            else:
                require(len(notes) == 1 and end - start > 1.60, "Short NO")
            yield wav, dict(source=row["real"], midi=row["midi"], velocity=v, onset=start + offset,
                            duration_ms=1000 * (end - start))

    for k, d in RE:
        yield "repeat", k, tuple(upright(k, "RE", d))
    for k in HOLD:
        yield "velocity", k, (grand(k, 34), grand(k, 89))
    for k, d, v in NO:
        first, = upright(k, "NO", d)
        require(abs(first[1]["velocity"] - v) <= 1, "Unmatched command")
        yield "instrument", k, (first, grand(k, v))
    yield "copy", 60, (grand(60, 56),)


def clip(wav, info, short):
    rate, raw = h.m.fs.read(wav, seconds=5)
    left = round((info["onset"] - 0.04) * rate)
    seconds = 0.52 if short else st.SECONDS
    end = left + round(seconds * rate)
    require(end <= len(raw) and left >= -0.04 * rate, "Invalid crop")
    # Filter only up to this cut for RE to exclude any influence from the following strike.
    x = h.c.highpass(rate, raw[:end] if short else raw)[max(0, left):end]
    x = np.pad(x, ((max(0, -left), 0), (0, 0)))
    g = gcd(st.RATE, rate)
    y = resample_poly(x, st.RATE // g, rate // g, axis=0)
    y = l.ear.normalized(y, dict(l.LENGTHS, seconds=seconds))

    def window(a, b):
        return y[48 * (40 + a):48 * (40 + b)]

    early = window(20, 160)
    late = window(390, 440) if short else window(850, 1050)
    power = abs(np.fft.rfft(early * np.hanning(len(early))[:, None], axis=0)) ** 2
    freq = np.fft.rfftfreq(len(early), 1 / st.RATE)
    band = freq <= 16000
    fraction = power[band & (freq >= 2000)].sum() / power[band & (freq >= 20)].sum()
    details = dict(info, prepad=max(-left, 0) / rate, high_db=float(10 * np.log10(fraction)),
                   decay_db=float(10 * np.log10(np.mean(late**2) / np.mean(early**2))))
    return np.pad(y, ((0, st.N - len(y)), (0, 0))), details


def design(seed):
    rng = random.Random(seed)
    sessions = {"j27": [], "j28": []}
    positions = iter(sum((choice.balanced(4, rng) for _ in range(3)), []))
    inputs = {}
    for group, key, pair in sources():
        parts, info = zip(*(clip(w, meta, group == "repeat") for w, meta in pair), strict=True)
        label = f"{group}-{key}"
        inputs[label] = info
        if group == "copy":
            for tasks, side in zip(sessions.values(), choice.balanced(2, rng), strict=True):
                tasks.extend(choice.controls("F", side, parts[0], None, None))
            continue
        a, b = parts
        require(not np.array_equal(a, b), "Duplicate primary")
        item = dict(id=label, group=group, midi=key, kind="primary")
        pos = next(positions)
        sessions["j27"].append(choice.task("F", item, pos, a, b))
        sessions["j28"].append(choice.task("F", item, choice.reverse(pos), a, b))
    return sessions, rng, dict(archives=PINS, pairs=inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else secrets.randbits(128)
    sessions, rng, inputs = design(seed)
    deps = [__file__, Path(__file__).with_suffix(".md"), proof.__file__, proof.TAKE, l.__file__,
            h.__file__, h.c.__file__, h.m.__file__, h.m.fs.__file__, l.ear.__file__, p.__file__]
    choice.prepare(args.out, sessions, "F", "R49f", seed, rng, deps, inputs)
