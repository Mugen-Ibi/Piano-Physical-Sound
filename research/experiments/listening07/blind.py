"""Blinded stereo comparisons for the concert grand and the finale.

Full renders first. No per-note retriggers, per-channel trims or compression.
Controls are listening diagnostics only. Never distribute them as interpretations.
"""

import argparse
import csv
import hashlib
import json
import random
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from research.experiments.demo07.inspect_wav import decode
from research.tools.moonlight_review import K, RATE


def clip(path, start, length):
    with wave.open(str(path), "rb") as stream:
        if stream.getparams()[:3] != (2, 3, RATE):
            raise ValueError("Expected the native stereo PCM24 render")
        frames = round(length * RATE)
        stream.setpos(round(start * RATE))
        audio = decode(stream.readframes(frames)) / 2**23
    if len(audio) != frames:
        raise ValueError("Short source")
    return audio


def energy(audio):
    return np.mean(np.square(sosfilt(K, audio, axis=0)))


def pair(a, b):
    # Equal K-weighted mean square over each *excerpt*, same scalar on
    # both channels. Keep headroom for the louder peak in either signal.
    levels = np.sqrt([energy(a), energy(b)])
    gain = np.min([.04, .80 * levels[0] / abs(a).max(), .80 * levels[1] / abs(b).max()]) / levels
    result = []
    for x, g in zip((a, b), gain, strict=True):
        x = x * g
        x[:240] *= np.linspace(0, 1, 240)[:, None]
        x[-960:] *= np.linspace(1, 0, 960)[:, None]
        result.append(x)
    return result, gain.tolist()


def save(path, x):
    if path.exists() or not np.isfinite(x).all() or abs(x).max() >= .99:
        raise ValueError("Unsafe output")
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, RATE, 0, "NONE", ""))
        stream.writeframes(np.rint(x * 32767).astype("<i2").tobytes())
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(folder, a, b, c, d, measures, seed):
    takes = {"A": a, "B": b, "C": c / "moonlight-iii.wav", "D": d / "moonlight-iii.wav"}
    with measures.open("r", encoding="utf8") as f:
        times = {int(r["m"]): (float(r["base_s"]), float(r["start_s"]))
                 for r in csv.DictReader(f) if r["repeat"] == "0"}
    rng = random.Random(seed)
    folder.mkdir(parents=True)
    key = []
    # Some pairs are identical. Others include a clearly audible bandwidth
    # reduction at matched levels. Neither contributes to the main comparison.
    stimuli = [
        ("steps", 0., "CD"), ("steps", 4.05, "CD"), ("steps", 7.35, "CD"),
        ("touch", 5.85, "CD"), ("spindle", 8., "CD"), ("prism", 8., "CD"),
        ("moonlight", 2, "AB"), ("moonlight", 49, "CD"), ("moonlight", 164, "CD"),
        ("moonlight", 188, "AB"),
        ("steps", 11.1, "DD"), ("moonlight", 103, "CC"),
        ("steps", 0., "LF"), ("moonlight", 164, "LF"),
    ]
    rng.shuffle(stimuli)
    for number, (tune, mark, labels) in enumerate(stimuli, 1):
        kind = "filter" if labels == "LF" else "same" if labels[0] == labels[1] else "engine"
        frame = labels[0] if kind != "filter" else "D"
        start = max(0., times[mark][int(frame in "CD")] - .04) if tune == "moonlight" else mark

        def source(label):
            take = "D" if kind == "filter" else label
            name = takes[take] if tune == "moonlight" else (d if take == "D" else c) / (tune + ".wav")
            x = clip(name, start, 3.25)
            return sosfilt(butter(6, 1550., fs=RATE, output="sos"), x, axis=0) if label == "F" else x

        if rng.randrange(2):
            labels = labels[::-1]
        audio, gains = pair(*map(source, labels))
        choice = rng.randrange(2)
        sig = [save(folder / f"{number:02}{letter}.wav", x)
               for letter, x in zip("ABX", [*audio, audio[choice]], strict=True)]
        key.append(dict(number=number, type=kind, order=labels, x="AB"[choice],
                        piece=tune, cue=mark, start_s=start, gain=gains, sha256=sig))
    # The second panel holds the acoustic model fixed within a pair.
    readings = [(1, "AC"), (21, "BD"), (49, "AC"), (76, "BD"), (103, "AC"), (188, "BD"),
                (189, "AC"), (197, "BD")]
    rng.shuffle(readings)
    for number, (bar, labels) in enumerate(readings, 1):
        if rng.randrange(2):
            labels = labels[::-1]
        positions = [max(0., times[bar][int(label in "CD")] - .15) for label in labels]
        audio, gains = pair(*(clip(takes[label], t, 9.) for label, t in zip(labels, positions, strict=True)))
        sig = [save(folder / f"P{number:02}{letter}.wav", x)
               for letter, x in zip("AB", audio, strict=True)]
        key.append(dict(number=number, type="performance", order=labels, cue=bar,
                        start_s=positions, gain=gains, sha256=sig))
    with folder.with_suffix(".json").open("x", encoding="utf8") as f:
        json.dump({"seed": seed, "key": key}, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("folder", "a", "b", "c", "d", "measures"):
        ap.add_argument(name, type=Path)
    ap.add_argument("--seed", type=int, required=True)
    prepare(**vars(ap.parse_args()))
