"""Compare local Aalto part-pedaling studies with the damper response of an Atelier build.

Run with --help for options. See docs/dampers.md for alignment assumptions and limitations.
Recordings must be obtained separately. No access to them by the instrument.
"""
import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

# Lehtonen, Askenfelt & Vﾃ､limﾃ､ki, JASA 126 (2009), Fig. 1 sound examples.
# Key, estimated release (s from attack), SHA256 of the three-take mono file.
NOTES = {
    "C1": (24, .95, "326353ef72bf4b749797192c31d8025ab1b984ed9dcc0b48ff3e12a5ad0a0c06"),
    "A1": (33, 1., "a5825758a134fd445b28afa70ff7899aa39a1c48398006eb3235983f99b9670d"),
    "G2": (43, .70, "3ed7b312d171e141dccdf11edb2fa426e2c39a5b5995085582c615bdd5be9437"),
    "G3": (55, .95, "0eb5964ad00eb8c2528e65c7014ede0edaadf20eb13e480ffdda52285054f54e"),
    "D4": (62, .82, "5ff4c98af53363912da6af20811cb7afd78becc50efe281ba4ae247fb135972a"),
    "A4": (69, .70, "f6b161bb8226c267d6e998f2a3eb053c50a935c2db8c788bfc9f707d2b11f4da"),
}
TIMES = {"dry": [50, 100, 150, 250, 400], "part": [100, 250, 400, 700, 1200],
         "full": [100, 250, 400, 700, 1200]}


def takes(folder, name):
    path = folder / (name + "_np_pp_fp.wav")
    if not path.is_file() or path.stat().st_size > 4_000_000:
        raise ValueError(f"Invalid recording for {name}")
    if hashlib.sha256(path.read_bytes()).hexdigest() != NOTES[name][2]:
        raise ValueError(f"Unexpected recording for {name}")
    rate, y = wavfile.read(path)
    nonzero = np.flatnonzero(y)
    cuts = nonzero[1 + np.flatnonzero(np.diff(nonzero) > .22 * rate)]
    if len(cuts) != 2:
        raise ValueError(f"Expected three takes for {name}")
    return [(rate, take) for take in np.split(y, cuts)]


def response(take, name, mode, reference=False, shift=0):
    rate, pcm = take
    key, release, _ = NOTES[name]
    f = 440 * 2 ** ((key - 69) / 12)
    # Exclude rumble, prominent after the string has stopped in the recordings.
    sos = butter(5, [.75 * f, 5000], fs=rate, btype="bandpass", output="sos")
    y = sosfilt(sos, pcm.astype(float) if reference else pcm.mean(axis=1))
    if not np.isfinite(y).all() or abs(y).max() < 1e-9:
        raise ValueError(f"Invalid audio for {name} {mode}")
    if reference:
        release += np.flatnonzero(abs(y) > .06 * abs(y).max())[0] / rate + shift / 1000

    def level(ms):
        center = round(rate * (release + ms / 1000))
        half = round(.030 * rate)
        if center < half or center + half > len(y):
            raise ValueError(f"Short recording for {name} {mode}")
        return 10 * np.log10(np.mean(y[center-half:center+half] ** 2) + 1e-24)

    base = level(-60)
    return np.array([level(t) - base for t in TIMES[mode]])


def compare(exe, recordings, depth, velocity, keep):
    tasks = [(name, mode, cc) for name in NOTES
             for mode, cc in zip(TIMES, [0, depth, 127], strict=True)]
    refs = {name: dict(zip(TIMES, takes(recordings, name), strict=True)) for name in NOTES}

    def render(task):
        name, mode, cc = task
        key, release, _ = NOTES[name]
        score = keep / f"{name}-{mode}.piano"
        with score.open("x", encoding="ascii") as file:
            file.write(f"piano 1\ntempo 0 60\npedal 0 {cc}\n"
                       f"n 0.1 {key} {release} {velocity}\npedal 2.6 0\nend 3\n")
        dest = score.with_suffix(".wav")
        subprocess.run([exe, "render", score.name, dest.name], cwd=keep, check=True,
                       stdout=subprocess.DEVNULL)
        rate, pcm = wavfile.read(dest)
        return response((rate, pcm[round(.1 * rate):]), name, mode)

    with ThreadPoolExecutor(max_workers=4) as pool:
        model = dict(zip(tasks, pool.map(render, tasks), strict=True))

    def summary(shift):
        out = {}
        for mode in TIMES:
            observed = [response(refs[name][mode], name, mode, True, shift) for name in NOTES]
            predicted = [model[t] for t in tasks if t[1] == mode]
            err = np.maximum(observed, -32) - np.maximum(predicted, -32)
            out[mode] = float(np.abs(err).mean().round(3))
        return out

    rows = []
    for name, mode, cc in tasks:
        ref = response(refs[name][mode], name, mode, True)
        rows.append({"note": name, "mode": mode, "cc64": cc, "observed": ref.round(2).tolist(),
                     "model": model[name, mode, cc].round(2).tolist()})
    return {"velocity": velocity, "part_cc64": depth, "ms": TIMES, "mae_db": summary(0),
            "mae_shift_ms": {str(t): summary(t) for t in [-40, 40]}, "relative_db": rows}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe", type=Path)
    p.add_argument("--reference", type=Path, required=True, help="directory of 6 *_np_pp_fp.wav files")
    p.add_argument("--depth", type=int, default=64, help="partial pedal CC64 value, 1 to 126")
    p.add_argument("--velocity", type=int, default=76)
    p.add_argument("--keep", type=Path, help="new directory for comparison renders and scores")
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    if not (0 < a.depth < 127 and 1 <= a.velocity <= 127):
        p.error("expected depth 1..126 and velocity 1..127")
    if a.keep:
        a.keep.mkdir(parents=True)
    with TemporaryDirectory() as tmp:
        result = compare(a.exe.resolve(strict=True), a.reference, a.depth, a.velocity, a.keep or Path(tmp))
    with a.out.open("x", encoding="utf-8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
        f.write("\n")
    print(result["mae_db"], result["mae_shift_ms"])


if __name__ == "__main__":
    main()
