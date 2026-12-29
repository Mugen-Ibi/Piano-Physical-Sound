"""Private research only. Compare the instrument with two familiar development pianos.
No externally recorded sound belongs in the distribution or repository.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly

from .blind import RATE, energy, save

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import field_study as field


def note(p):
    rate, x = field.read(p)
    pos = int(np.argmax(abs(x).max(axis=1) >= .12 * abs(x).max()))
    pre = round(.010 * rate)
    x = np.pad(x[max(0, pos - pre):pos + round(rate * 1.59)], ((max(0, pre - pos), 0), (0, 0)))
    x = resample_poly(x, RATE, rate, axis=0)[:76800]
    if x.shape != (76800, 2):
        raise ValueError("Need 1.6 s of stereo")
    x[:240] *= np.linspace(0, 1, 240)[:, None]
    x[-3600:] *= np.linspace(1, 0, 3600)[:, None]
    return x


def prepare(exe, folder, seed):
    keys = [36, 48, 60, 66, 74, 84, 96, 105]
    rng = random.Random(seed)
    rng.shuffle(keys)
    folder.mkdir(parents=True)
    raw = folder.with_name(folder.name + "-tones")
    raw.mkdir()
    rows = []
    for i, k in enumerate(keys, 1):
        if k % 3 == 1:
            raise ValueError("Only the dev subset")
        items = {"P": Path(f"build-grand/ref/plath/{k}-f.wav"),
                 "Y": Path(f"build-rd-ref/bivib/open/{k}-100.wav"),
                 "J": field.render(exe.resolve(), raw.resolve(), k, 102)}
        order = list(items)
        rng.shuffle(order)
        samples = [note(items[t]) for t in order]
        levels = np.sqrt([energy(x[:21600]) for x in samples])
        target = min(.055, *(.82 * g / abs(x).max() for g, x in zip(levels, samples, strict=True)))
        digest = [save(folder / f"{i:02}{letter}.wav", x * g)
                  for letter, x, g in zip("ABC", samples, target / levels, strict=True)]
        rows.append(dict(key=k, order="".join(order), sha256=digest))
    with folder.with_suffix(".json").open("x", encoding="utf8") as f:
        json.dump({"seed": seed, "rows": rows}, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("exe", type=Path)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--seed", type=int, required=True)
    prepare(**vars(ap.parse_args()))
