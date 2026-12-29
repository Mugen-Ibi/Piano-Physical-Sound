"""R06. Compare the six local Aalto pedal triplets with two Atelier builds.

Only isolated development notes are rendered. No audio is embedded in the report.
See docs/rd07/pedal.md for limitations, alignment and the separate CPU checks.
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

import dampers
import halo
from acoustics import estimate_partials

CONDITIONS = (("dry", 0, 76), ("part", 64, 76), ("full", 127, 76),
              ("part", 60, 76), ("part", 68, 76), ("part", 64, 62), ("part", 64, 92))


def off_partial(y, rate, pitch, stiffness):
    """Off-partial dB relative to the first window, and relative to each window."""
    fraction = np.array(halo.residual(y, rate, pitch, stiffness, halo.START_MS))
    hz = np.arange(rate // 2 + 1)
    band = (hz > max(.75 * pitch, 40)) & (hz < min(3300, 16 * pitch))
    levels = []
    for ms in halo.START_MS:
        start, end = round(rate * ms / 1000), round(rate * (ms + halo.WINDOW_MS) / 1000)
        x = y[start:end]
        spectrum = np.fft.rfft(x * np.hanning(len(x)), rate)
        levels.append(10 * np.log10(np.sum(abs(spectrum[band]) ** 2)))
    return fraction + np.subtract(levels, levels[0]), fraction


def measure(take, note, mode, reference):
    rate, pcm = take
    if not (32000 <= rate <= 192000 and pcm.ndim in (1, 2) and
            pcm.shape[1:] == (() if reference else (2,)) and np.isfinite(pcm).all()
            and len(pcm) >= rate * 2):
        raise ValueError(f"Invalid audio for {note}")
    nominal = 440 * 2 ** ((dampers.NOTES[note][0] - 69) / 12)
    sos = butter(4, [max(23, .75 * nominal), 6000], btype="bandpass", fs=rate, output="sos")
    y = sosfilt(sos, pcm.astype(float) if reference else pcm.mean(axis=1))
    if not 1.e-9 < abs(y).max() < np.inf:
        raise ValueError(f"Silent or invalid signal for {note}")
    onset = np.argmax(abs(y) > .06 * abs(y).max()) if reference else round(rate * .1)
    fit = y[onset:onset + round(rate * 1.2)]
    pitch, b, _ = estimate_partials(np.column_stack((fit, fit)), rate, nominal)
    if not b:
        raise ValueError(f"Cannot fit partials for {note}")
    residual, fraction = off_partial(y[onset:], rate, pitch, b)
    aligned = take if reference else (rate, pcm[onset:])
    return dict(off=residual, fraction=fraction, release=dampers.response(aligned, note, mode, reference))


def render(exe, note, condition, folder):
    mode, depth, velocity = condition
    key, length, _ = dampers.NOTES[note]
    with TemporaryDirectory(dir=folder) as tmp:
        path = Path(tmp)
        (path / "probe.piano").write_text(
            f"piano 1\ntempo 0 60\npedal 0 {depth}\nn 0.1 {key} {length} {velocity}\n"
            "pedal 2.6 0\nend 3\n", encoding="ascii")
        subprocess.run([exe, "render", "probe.piano", "probe.wav"], cwd=tmp, check=True,
                       stdout=subprocess.DEVNULL)
        take = wavfile.read(path / "probe.wav")
    rate, pcm = take
    stop = round(rate * (.1 + length if mode == "dry" else 2.6))
    return measure(take, note, mode, False), hashlib.sha256(pcm[:stop].tobytes()).hexdigest()


def rounded(a):
    return np.round(a, 4).tolist()


def summary(ref, model, quiet, shifts):
    delta = np.array([row["off"] - obs["off"] for obs, row in zip(ref, model, strict=True)])
    frac = np.array([row["fraction"] - obs["fraction"] for obs, row in zip(ref, model, strict=True)])
    prominent = np.array([obs["off"] for obs in ref]) >= quiet[:, None] + 8
    release = np.maximum([row["release"] for row in model], -32)
    return dict(off_mae=rounded(abs(delta).mean()), off_by_window=rounded(abs(delta).mean(axis=0)),
                off_by_note=rounded(abs(delta).mean(axis=1)), off_bias=rounded(delta.mean()),
                prominent_count=int(prominent.sum()),
                prominent_mae=rounded(abs(delta[prominent]).mean()) if prominent.any() else None,
                fraction_mae=rounded(abs(frac).mean()),
                release_mae={str(ms): rounded(abs(release - np.maximum(values, -32)).mean())
                             for ms, values in shifts.items()})


def compare(baseline, candidate, reference, folder, jobs=2):
    recordings = {name: dict(zip(dampers.TIMES, dampers.takes(reference, name), strict=True))
                  for name in dampers.NOTES}
    refs = {mode: [measure(row[mode], name, mode, True) for name, row in recordings.items()]
            for mode in dampers.TIMES}
    quiet = np.array([row["off"][-1] for row in refs["dry"]])
    report = dict(notes=list(dampers.NOTES), window_starts_ms=halo.START_MS, window_ms=halo.WINDOW_MS,
                  reference_sha256={note: item[2] for note, item in dampers.NOTES.items()},
                  reference={mode: [{k: rounded(v) for k, v in row.items()} for row in rows]
                             for mode, rows in refs.items()}, trials=[])
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for condition in CONDITIONS:
            mode, depth, velocity = condition
            shifts = {ms: [dampers.response(row[mode], name, mode, True, ms)
                           for name, row in recordings.items()] for ms in (-40, 0, 40)}
            trial = dict(mode=mode, cc64=depth, velocity=velocity)
            hashes = []
            for label, exe in (("baseline", baseline), ("candidate", candidate)):
                def run(name):
                    return render(exe, name, condition, folder)
                rows, digest = zip(*pool.map(run, dampers.NOTES), strict=True)
                hashes.append(digest)
                trial[label] = summary(refs[mode], rows, quiet, shifts)
                if condition in CONDITIONS[:3]:
                    trial[label]["values"] = [{k: rounded(v) for k, v in row.items()} for row in rows]
            trial["identical_prefix"] = sum(a == b for a, b in zip(*hashes, strict=True))
            report["trials"].append(trial)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--candidate", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--jobs", type=int, choices=(1, 2, 3), default=2)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.out.exists():
        p.error("Use a new output file")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    data = compare(args.baseline.resolve(strict=True), args.candidate.resolve(strict=True),
                   args.reference, args.out.parent.resolve(), args.jobs)
    with args.out.open("x", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2, allow_nan=False)
        fp.write("\n")
    for trial in data["trials"]:
        print(trial["mode"], trial["cc64"], trial["velocity"], trial["baseline"]["off_mae"],
              trial["candidate"]["off_mae"])


if __name__ == "__main__":
    main()
