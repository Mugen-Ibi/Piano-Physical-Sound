"""Blind comparison of two synthesized tones against a real reference."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import secrets
import statistics

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

import acoustics as ac


def mono(rate, samples):
    stereo = ac.listening_clip(rate, samples)
    clip = resample_poly(stereo.mean(axis=1), 1, 3)
    return clip / np.std(clip[640:3520])


def prepare(first, second, name, reserve, bass=False):
    if first == second:
        raise ValueError("choose two different models")
    subsets = [False, True] if bass else [reserve]
    directory = ac.CACHE / ("comparison-" + ac.suffix(name, False))
    directory.mkdir(exist_ok=False)
    expected = {}
    for label in ["iowa", first, second]:
        expected[label] = {(int(row["midi"]), int(row["velocity"])): row["sha256"]
                           for subset in subsets
                           for row in ac.read_results(ac.suffix(label, False, not subset, subset))}
    rng = secrets.SystemRandom()
    pool = [(*item, ac.appendix(False, not subset, subset)) for subset in subsets
            for item in ac.collection(test_set=not subset, reserve=subset)]
    trials = ([t for t in pool if t[0] < 60 and t[2] == "ff"] if bass
              else [pool[3*i+(i+1) % 3] for i in range(14)])
    rng.shuffle(trials)
    answers = {}
    reverse = [True, False] * (len(trials)//2)
    rng.shuffle(reverse)
    for i, (mid, note, dyn, velocity, suffix) in enumerate(trials, 1):
        fs, original, checksum = ac.iowa(note, dyn, False)
        if checksum != expected["iowa"][mid, velocity]:
            raise ValueError("reference has changed")
        order = [first, second]
        if reverse[i-1]:
            order.reverse()
        clips = [mono(fs, original)]
        for label in order:
            path = ac.CACHE / (label + suffix) / f"{mid}-{velocity}.wav"
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected[label][mid, velocity]:
                raise ValueError("render has changed")
            fs, samples = wavfile.read(path)
            clips.append(mono(fs, samples.astype(float)/2**31))
        silence = np.zeros(6400)
        joined = np.hstack([clips[0], silence, clips[1], silence, clips[2]])
        wavfile.write(directory/f"item-{i:02d}.wav", 16000,
                      np.rint(joined*29000/max(abs(joined))).astype("int16"))
        answers[i] = {"key": note, "dynamic": dyn, "order": order}
    (directory/"answer-key.json").write_text(json.dumps(answers, indent=2), encoding="utf-8")
    with (directory/"responses.csv").open("x", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(["trial", "closer", "a_naturalness", "b_naturalness", "comments"])
        for i in answers:
            writer.writerow([f"{i:02d}", "", "", "", ""])
    print(directory)


def score(key, responses):
    remaining = json.loads(Path(key).read_text(encoding="utf-8"))
    if len(remaining) not in (12, 14):
        raise ValueError("expected 12 or 14 trials")
    labels = set(remaining["1"]["order"])
    ratings = {label: [] for label in labels}
    counts = Counter()
    with Path(responses).open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            order = remaining.pop(str(int(row["trial"])))["order"]
            if len(labels) != 2 or set(order) != labels or row["closer"] not in ("A", "B", "tie"):
                raise ValueError("invalid trial")
            counts["tie" if row["closer"] == "tie" else order["AB".index(row["closer"])]] += 1
            for letter, label in zip("ab", order, strict=True):
                value = int(row[letter+"_naturalness"])
                if not 1 <= value <= 5:
                    raise ValueError("ratings must be 1 to 5")
                ratings[label].append(value)
    if remaining:
        raise ValueError("incomplete response")
    print(dict(counts))
    for label, items in sorted(ratings.items()):
        print(label, "median", statistics.median(items), "mean", round(statistics.mean(items), 2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare", nargs=3, metavar=("MODEL1", "MODEL2", "SESSION"))
    group.add_argument("--score", nargs=2, metavar=("KEY", "RESPONSES"))
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--reserve", action="store_true")
    subset.add_argument("--bass", action="store_true", help="fortissimo D, E, G, B below middle C")
    args = parser.parse_args()
    if args.prepare:
        prepare(*args.prepare, args.reserve, args.bass)
    else:
        score(*args.score)
