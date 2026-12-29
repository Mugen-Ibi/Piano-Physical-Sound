"""A follow-up on phrasing only. Same rendering engine and bar boundaries."""

import argparse
import csv
import json
import random
from pathlib import Path

from .blind import clip, pair, save


def prepare(folder, first, second, measures, seed):
    with measures.open("r", encoding="utf8") as f:
        times = {(int(r["m"]), int(r["repeat"])): float(r["start_s"]) for r in csv.DictReader(f)}
    rng = random.Random(seed)
    folder.mkdir(parents=True)
    key = []
    # Four concerns in the previous panel, then the second exposition and
    # corresponding material from the recapitulation. Preserve leading breath.
    cues = [(21, 25, 0), (49, 53, 0), (76, 82, 0), (103, 107, 0),
            (21, 25, 1), (49, 53, 1), (117, 121, 0), (144, 148, 0)]
    rng.shuffle(cues)
    for n, (begin, end, repeat) in enumerate(cues, 1):
        t = times[begin, repeat] - (.55 if begin == 103 else .24)
        length = times[end, repeat] - t + .12
        audio, gains = pair(clip(first, t, length), clip(second, t, length))
        order = [0, 1]
        rng.shuffle(order)
        sig = [save(folder / f"{n:02}{label}.wav", audio[i]) for label, i in zip("AB", order, strict=True)]
        key.append(dict(number=n, from_bar=begin, end_exclusive=end, repeat=repeat, start=t,
                        length=length, order=order, gain_by_take=gains, sha256=sig))
    with folder.with_suffix(".json").open("x", encoding="utf8") as f:
        json.dump({"seed": seed, "key": key}, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "first", "second", "measures"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--seed", type=int, required=True)
    prepare(**vars(ap.parse_args()))
