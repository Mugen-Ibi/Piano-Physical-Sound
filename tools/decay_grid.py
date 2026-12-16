"""Compare two Atelier builds on isolated keys with damper and shift pedals.

The CLI renders a fresh score per condition, including pedal travel and the
post-release tail. Requires NumPy and SciPy. No external recordings.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import itertools
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from scipy.io import wavfile


KEYS = (21, 25, 28, 29, 31, 32, 36, 40, 41, 43, 44, 47, 55, 60,
        68, 72, 75, 76, 79, 80, 81, 83, 85, 88, 90, 94, 100, 108)
VELOCITIES = (32, 62, 90, 116)
DAMPER = (0, 56, 78, 127)
SHIFT = (0, 50, 127)
WINDOWS = {"attack": (0, .02), "body": (.02, .2), "pedalled": (.85, 1.05),
           "released": (1.85, 2.05), "end": (4.6, 5.0)}


def score(key, velocity, damper, shift):
    note = "C C# D D# E F F# G G# A A# B".split()[key % 12] + str(key // 12 - 1)
    # At 120 bpm the key goes down at .25 s and up at .55 s. Both
    # controls return 1.25 s after the strike. No earlier note can bleed in.
    return (f"piano 1\ntempo 1:1 120\npedal 1:1 {damper}\nsoft 1:1 {shift}\n"
            f"n 1:1.5 {note} 0.6 {velocity} test 0 1\n"
            "pedal 1:4 0\nsoft 1:4 0\nend 2:1\n")


def measure(path):
    rate, x = wavfile.read(path)
    if rate != 48000 or x.dtype != np.int32 or x.shape != (6 * rate, 2):
        raise ValueError(f"unexpected WAV format in {path.name}")
    # scipy.io.wavfile reads signed PCM24 left-justified in int32.
    x = x.astype(np.float64) / 2**31
    if np.max(np.abs(x)) >= .999:
        raise ValueError(f"near full scale in {path.name}")
    x = x[rate // 4:]
    result = []
    for a, b in WINDOWS.values():
        y = x[round(rate * a):round(rate * b)]
        result.append(10 * np.log10(max(1e-18, np.mean(y * y))))
    return result


def run(exes, jobs):
    cases = list(itertools.product(KEYS, VELOCITIES, DAMPER, SHIFT))
    with tempfile.TemporaryDirectory(prefix="atelier-grid-") as temp:
        def pair(case):
            src = Path(temp) / ("-".join(map(str, case)) + ".piano")
            src.write_text(score(*case), encoding="ascii")
            wav = src.with_suffix(".wav")
            levels = []
            for exe in exes:
                subprocess.run([exe.resolve(), "render", src.name, wav.name], cwd=temp, check=True)
                levels.append(measure(wav))
                wav.unlink()
            return levels

        with ThreadPoolExecutor(jobs) as pool:
            levels = np.array(list(pool.map(pair, cases)))
    return np.array(cases), levels


def summarize(cases, levels):
    delta = levels[:, 1] - levels[:, 0]
    fields = ("key", "velocity", "cc64", "cc67")

    def group(mask):
        out = {"pairs": int(mask.sum())}
        for i, name in enumerate(WINDOWS):
            change = delta[mask, i]
            out[name] = [round(float(x), 4) for x in
                         (np.mean(change), np.mean(abs(change)), np.max(abs(change)))]
        return out

    worst = {}
    for i, name in enumerate(WINDOWS):
        j = np.argmax(abs(delta[:, i]))
        worst[name] = {**dict(zip(fields, cases[j].tolist())),
                       "dbfs": levels[j, :, i].round(4).tolist()}
    # The end window includes dither. Also report the loudest residual for
    # each engine so that an inaudible change is not mistaken for a stuck key.
    groups = {"all": group(np.ones(len(cases), dtype=bool))}
    for col in range(1, len(fields)):
        for value in np.unique(cases[:, col]):
            groups[f"{fields[col]}={value}"] = group(cases[:, col] == value)
    for a, b in ((21, 28), (29, 40), (41, 46), (47, 71), (72, 88), (89, 108)):
        groups[f"keys={a}-{b}"] = group((cases[:, 0] >= a) & (cases[:, 0] <= b))
    return {"keys": KEYS, "velocity": VELOCITIES, "cc64": DAMPER, "cc67": SHIFT,
            "seconds_from_note_on": WINDOWS, "groups": groups, "largest_change": worst,
            "peak_window_rms_dbfs": dict(zip(WINDOWS, levels.max(axis=0).T.round(4).tolist()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    programs = [args.before.resolve(), args.after.resolve()]
    print(json.dumps({
        "executable_sha256": [hashlib.sha256(p.read_bytes()).hexdigest() for p in programs],
        "order": ["before", "after"],
        "group_db": ["mean change", "mean absolute change", "largest absolute change"],
        **summarize(*run(programs, args.jobs))
    }, indent=2))
