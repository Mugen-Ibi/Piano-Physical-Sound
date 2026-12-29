"""Compare frozen Atelier builds to 24 Yamaha C5 notes. No synthesis uses recordings.

Alexander Holm, Salamander Grand Piano V3, CC BY 3.0. See docs/second_piano.md.
"""
import argparse
import csv
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
from urllib.parse import quote
from urllib.request import urlopen

import numpy as np
from scipy.io import wavfile

import acoustics as a

CACHE = a.ROOT / "build" / "second"
REVISION = "3382bf9496bba2486f5ab0de55a264d1dfc38404"
BASE = f"https://raw.githubusercontent.com/sfzinstruments/SalamanderGrandPiano/{REVISION}/Samples/"
MAX_FILE = 4 * 1024 * 1024
NOTES = {33: "A1", 42: "F#2", 51: "D#3", 60: "C4", 66: "F#4", 75: "D#5", 84: "C6", 90: "F#6"}
LAYERS = {"pp": 2, "mf": 10, "ff": 15}


def reference(key, dynamic, expected):
    import soundfile as sf  # FLAC decoding, only for the optional comparison

    name = f"{key}v{LAYERS[dynamic]}.flac"
    file = CACHE / "reference" / name
    local = file.exists()
    if local:
        with file.open("rb") as source:
            data = source.read(MAX_FILE + 1)
    else:
        with urlopen(BASE + quote(name), timeout=30) as source:
            data = source.read(MAX_FILE + 1)
    sha = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_FILE or not data.startswith(b"fLaC") or (expected and sha != expected):
        raise ValueError(f"unexpected data or hash mismatch for {name}")
    with sf.SoundFile(BytesIO(data)) as source:
        if (source.format, source.subtype, source.channels, source.samplerate) != ("FLAC", "PCM_24", 2, 48000):
            raise ValueError(f"unexpected FLAC format for {name}")
        audio = source.read(5 * 48000)
    if not local:
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open("xb") as dest:
            dest.write(data)
    return audio, sha


def render(exe, folder, midi, velocity):
    wav = folder / f"{midi}-{velocity}.wav"
    subprocess.run([str(exe), "tone", str(midi), str(velocity), "5", str(wav)],
                   cwd=a.ROOT, check=True, stdout=subprocess.DEVNULL)
    rate, samples = wavfile.read(wav)
    if rate != 48000 or samples.shape != (240000, 2) or samples.dtype != np.int32:
        raise ValueError(f"unexpected stereo WAV format for {wav.name}")
    return samples.astype(float) / 2**31, hashlib.sha256(wav.read_bytes()).hexdigest()


def label(name):
    return "c5-" + a.suffix(name, False)


def measure(name, exe=None):
    folder = CACHE / name
    existing = (a.DATA / f"acoustic-{label(name)}.csv").exists()
    expected = {}
    if exe is not None:
        if not exe.is_file():
            raise FileNotFoundError(f"build Atelier or pass --exe, missing {exe}")
        if name == "reference" or existing:
            raise FileExistsError("choose an unused run name")
        folder.mkdir(parents=True, exist_ok=False)
    elif existing:
        expected = {(r["key"], r["dynamic"]): r["sha256"] for r in a.read_results(label(name))}
        if len(expected) != len(NOTES)*len(LAYERS):
            raise ValueError("incomplete reference table")
    rows = []
    for midi, key in NOTES.items():
        for dynamic in LAYERS:
            velocity = a.VELOCITIES[dynamic]
            if exe is None:
                audio, sha = reference(key, dynamic, expected[key, dynamic] if existing else None)
            else:
                audio, sha = render(exe, folder, midi, velocity)
            rows.append({"midi": midi, "key": key, "dynamic": dynamic, "velocity": velocity,
                         **a.measure(48000, audio, midi), "sha256": sha})
    if not existing:
        a.serialize(label(name), rows)
    print(f"{label(name)}: {len(rows)} notes verified")


def report(names):
    tables = [a.read_results(label(name)) for name in ["reference", *names]]
    # Match the observations for each metric across all builds, even if an upper
    # partial falls below the estimator's detection threshold in just one build.
    for rows in zip(*tables, strict=True):
        for field in ["B", *(f"h{i}_db" for i in range(1, 9))]:
            if any(r[field] is None for r in rows):
                for r in rows:
                    r[field] = None
    for name, table in zip(names, tables[1:], strict=True):
        print(f"{name} vs Yamaha C5")
        a.report(tables[0], table)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fetch", action="store_true", help="download or verify 24 FLAC files")
    action.add_argument("--run", metavar="NAME", help="render 24 notes into a new directory")
    action.add_argument("--report", nargs="+", metavar="NAME", help="compare on shared observations")
    parser.add_argument("--exe", type=Path, default=a.ROOT / "build" / "Release" / "atelier.exe")
    args = parser.parse_args()
    if args.fetch:
        measure("reference")
    elif args.run:
        measure(args.run, args.exe.resolve())
    else:
        report(args.report)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, csv.Error, ImportError, RuntimeError,
            subprocess.CalledProcessError) as error:
        raise SystemExit(f"second_piano: {error}") from error
