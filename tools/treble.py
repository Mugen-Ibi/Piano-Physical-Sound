"""Measure unseen Iowa flats and prepare blind X/A/B tests of two treble models."""
import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import secrets

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import acoustics as a
from compare_listening import mono
from second_piano import render


NOTES = {12*(octave+1)+step: f"{key}{octave}" for octave in range(3, 8)
         for step, key in [(1, "Db"), (8, "Ab"), (10, "Bb")]}
MODELS = ("seventh", "ring", "crown", "bronze")
KEY_FILE = a.ROOT / "build" / "tune" / "treble-key.json"


def measure(name, exe):
    tag = name + "-treble"
    directory = a.CACHE / tag
    if exe:
        directory.mkdir(parents=True, exist_ok=False)

    def trial(pair):
        midi, dyn = pair
        vel = a.VELOCITIES[dyn]
        if exe:
            x, checksum = render(exe, directory, midi, vel)
            fs = 48000
        else:
            fs, x, checksum = a.iowa(NOTES[midi], dyn, True)
        row = dict(midi=midi, key=NOTES[midi], dynamic=dyn, velocity=vel,
                   **a.measure(fs, x, midi), sha256=checksum)
        if not exe:
            # Same filtering and timing reference as acoustics.measure.
            data = sosfiltfilt(butter(3, 20, "highpass", fs=fs, output="sos"), x, axis=0)
            t = round(row["onset_s"] * fs)
            start = t - round(.10 * fs)
            end = t - round(.02 * fs)
            row["noise_dbfs"] = (10*np.log10(np.mean(data[start:end]**2) + 1e-20)
                                 if start >= 0 else None)
        return row

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(trial, [(m, d) for m in NOTES for d in a.VELOCITIES]))
    if (a.DATA / f"acoustic-{tag}.csv").exists():
        if [r["sha256"] for r in rows] != [r["sha256"] for r in a.read_results(tag)]:
            raise ValueError("recordings or renders differ from published measurements")
    else:
        a.serialize(tag, rows)
    print(tag, len(rows), "verified")


def prepare():
    dest = a.CACHE / "comparison-treble"
    if KEY_FILE.exists():
        raise FileExistsError(KEY_FILE)
    dest.mkdir(exist_ok=False)
    expected = {name: {(r["key"], r["dynamic"]): r["sha256"]
                       for r in a.read_results(name + "-treble")}
                for name in ["iowa", "ring", "crown"]}
    # Rotate pp, mf and ff across both octave and pitch class.
    trials = [(m, tuple(a.VELOCITIES)[(i + i//3 + 1) % 3]) for i, m in enumerate(NOTES)]
    rng = secrets.SystemRandom()
    rng.shuffle(trials)
    answers = {}
    for i, (midi, dyn) in enumerate(trials, 1):
        key = NOTES[midi]
        fs, data, checksum = a.iowa(key, dyn, False)
        if checksum != expected["iowa"][key, dyn]:
            raise ValueError("reference changed")
        clips = [mono(fs, data)]
        order = ["ring", "crown"]
        rng.shuffle(order)
        for name in order:
            path = a.CACHE / f"{name}-treble" / f"{midi}-{a.VELOCITIES[dyn]}.wav"
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected[name][key, dyn]:
                raise ValueError("render changed")
            fs, pcm = wavfile.read(path)
            clips.append(mono(fs, pcm.astype(float)/2**31))
        gap = np.zeros(6400)
        signal = np.hstack([clips[0], gap, clips[1], gap, clips[2]])
        wavfile.write(dest/f"item-{i:02d}.wav", 16000,
                      np.rint(signal * (29000 / max(abs(signal)))).astype("int16"))
        answers[i] = {"key": key, "dynamic": dyn, "order": order}
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    KEY_FILE.write_text(json.dumps(answers, indent=2), encoding="utf-8")
    with (dest/"responses.csv").open("x", newline="", encoding="utf-8") as fp:
        writer = csv.writer(fp)
        writer.writerow(["trial", "closer", "a_naturalness", "b_naturalness", "comments"])
        for i in answers:
            writer.writerow([f"{i:02d}", "", "", "", ""])
    print(dest)


def report():
    tables = [a.read_results(name + "-treble") for name in ("iowa", *MODELS)]
    for group in zip(*tables, strict=True):
        for field in ["B", *(f"h{i}_db" for i in range(1, 9))]:
            if any(row[field] is None for row in group):
                for row in group:
                    row[field] = None
    ref = tables[0]
    errors = [a.compare(ref, model) for model in tables[1:]]
    print("Iowa Db, Ab, Bb octaves 3-7; 45 takes; MAE on common observations")
    print("metric n", *MODELS)
    for name in errors[0]:
        values = np.array([e[name] for e in errors])
        print(name, values.shape[1], *values.mean(axis=1).round(2))
    excluded = [r for r in ref if (r["midi"] >= 105 or r["cents"] is None or abs(r["cents"]) > 55)]
    print("Excluded from primary table by standard pitch filter:",
          " ".join(r["key"] + "/" + r["dynamic"] for r in excluded) or "none")
    for masked in (False, True):
        print()
        print("Decay MAE in dB, primary pitch filter,",
              "only windows >=10 dB over pre-onset noise (-100 to -20 ms)"
              if masked else "no noise filter")
        print("time layer n", *MODELS)
        for field in ("change_1s_db", "change_2s_db"):
            for layer in (*a.VELOCITIES, "all"):
                rows = []
                for r, *models in zip(*tables, strict=True):
                    if r in excluded or layer not in (r["dynamic"], "all"):
                        continue
                    if masked and (r["noise_dbfs"] is None
                                   or r["body_dbfs"] + r[field] < r["noise_dbfs"] + 10):
                        continue
                    rows.append([abs(m[field]-r[field]) for m in models])
                values = np.mean(rows, axis=0).round(2) if rows else ["-"] * len(MODELS)
                print(field, layer, len(rows), *values)


def score(key, responses):
    answers = json.loads(key.read_text(encoding="utf-8"))
    if set(answers) != {str(i) for i in range(1, len(NOTES)+1)}:
        raise ValueError("expected 15 trials")
    scores = {"ring": [], "crown": []}
    wins = {"ring": 0, "crown": 0, "tie": 0}
    with responses.open(encoding="utf-8-sig", newline="") as fp:
        for row in csv.DictReader(fp):
            order = answers.pop(str(int(row["trial"])))["order"]
            choice = row["closer"]
            if sorted(order) != ["crown", "ring"] or choice not in ("A", "B", "tie"):
                raise ValueError("invalid response or answer key")
            wins["tie" if choice == "tie" else order["AB".index(choice)]] += 1
            for label, name in zip("ab", order, strict=True):
                rating = int(row[label+"_naturalness"])
                if not 1 <= rating <= 5:
                    raise ValueError("ratings must be 1 to 5")
                scores[name].append(rating)
    if answers:
        raise ValueError("incomplete response")
    print(wins)
    for name, values in scores.items():
        print(name, "median", np.median(values), "mean", np.mean(values).round(2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--fetch", action="store_true", help="download or verify Iowa prefix files")
    action.add_argument("--run", choices=MODELS, help="render a frozen model with --exe")
    action.add_argument("--report", action="store_true", help="compare measured CSV files")
    action.add_argument("--prepare", action="store_true", help="prepare 15 blinded X/A/B trials")
    action.add_argument("--score", nargs=2, type=Path, metavar=("KEY", "RESPONSES"))
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    if bool(args.run) != bool(args.exe):
        parser.error("--run and --exe must be supplied together")
    if args.fetch:
        measure("iowa", None)
    elif args.run:
        measure(args.run, args.exe.resolve())
    elif args.report:
        report()
    elif args.prepare:
        prepare()
    else:
        score(*args.score)


if __name__ == "__main__":
    main()
