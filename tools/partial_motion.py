"""Within-note changes in the distribution of power among resolved partials."""
import argparse
import hashlib
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from acoustics import CACHE, iowa, read_results, suffix


def movement(fs, audio, row):
    start = round(fs * row["onset_s"])
    x = sosfiltfilt(butter(3, 20, "highpass", output="sos", fs=fs), audio, axis=0)
    x = x[start:start + 2*fs].reshape(20, fs//10, 2)
    spectrum = np.fft.rfft(x * np.hanning(fs//10)[None, :, None], axis=1)
    power = (abs(spectrum)**2).sum(axis=2)
    hz = np.fft.rfftfreq(fs//10, 1/fs)
    n = np.arange(1, 41)
    b = row["B"] or .0008
    f = row["f1_hz"] * n * np.sqrt(1 + b*(n*n-1))
    bins = [power[:, abs(hz-partial) < max(13, .007*partial)].sum(axis=1)
            for partial in f if partial < 4100]
    windows = np.array(bins)[:, 1:]
    if not np.all(windows.sum(axis=0) > 0):
        raise ValueError("empty window")
    shares = windows / windows.sum(axis=0)
    return 100*np.mean(abs(np.diff(shares, axis=1)).sum(axis=0))


def evaluate(name, suffixes):
    rows = []
    for tag in suffixes:
        for row in read_results(name+tag):
            key = int(row["midi"])
            if not 21 <= key <= 87 or row["cents"] is None or abs(row["cents"]) > 55:
                continue
            if name == "iowa":
                fs, audio, sha = iowa(row["key"], row["dynamic"], False)
            else:
                path = CACHE/(name+tag)/f"{key}-{int(row['velocity'])}.wav"
                fs, audio = wavfile.read(path)
                audio = audio.astype(float) / 2**31
                sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if sha != row["sha256"]:
                raise ValueError("audio changed since measurement")
            rows.append((key, row["velocity"], movement(fs, audio, row)))
    return {(k, v): score for k, v, score in rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("labels", nargs="+")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--test-set", action="store_true")
    group.add_argument("--reserve", action="store_true")
    args = parser.parse_args()
    groups = ["-reserve"] if args.reserve else ["-test"] if args.test_set else ["", "-validation"]
    names = ["iowa", *(suffix(label, False) for label in args.labels)]
    tables = [evaluate(name, groups) for name in names]
    keys = set.intersection(*(set(t) for t in tables))
    print("MIDI n", *names, "(median) | paired MAE")
    for low, high in [(21,28), (29,40), (41,59), (60,72), (73,87)]:
        common = [i for i in sorted(keys) if low <= i[0] <= high]
        if common:
            values = np.array([[t[i] for i in common] for t in tables])
            print(f"{low}-{high}", len(common), np.median(values, axis=1).round(2),
                  np.mean(abs(values[1:] - values[0]), axis=1).round(2))
