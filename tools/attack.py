"""Measure the short, sub-fundamental component of the treble hammer attack."""
import csv
import sys
import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.io import wavfile
from acoustics import CACHE, iowa, suffix


def components(fs, audio, midi):
    def band(order, cutoff, kind, data):
        sos = butter(order, cutoff, btype=kind, fs=fs, output="sos")
        return sosfiltfilt(sos, data, axis=0)

    a = band(3, 45, "highpass", audio)
    start = np.argmax(np.max(np.abs(a), axis=1) > .12 * np.max(np.abs(a)))
    a = a[start:start + 2 * fs]
    if len(a) < fs:
        raise ValueError("insufficient signal")
    f = 440 * 2**((midi - 69) / 12)
    low = band(5, [50, f * .65], "bandpass", a)
    ref = np.mean(a[int(.02 * fs):int(.20 * fs)]**2)
    return [round(10 * np.log10(np.mean(x**2) / ref), 2)
            for x in [a[:int(.012 * fs)], low[:int(.025 * fs)]]]


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["source", "note", "attack_12ms_db", "low_25ms_db"])
    for midi, name in [(81, "A5"), (84, "C6"), (93, "A6"), (96, "C7")]:
        for source in ["iowa", *(suffix(v, False) for v in sys.argv[1:])]:
            if source == "iowa":
                fs, a, _ = iowa(name, "mf", False)
            else:
                fs, a = wavfile.read(CACHE / source / f"{midi}-76.wav")
                a = a.astype(float) / 2**31
            writer.writerow([source, name, *components(fs, a, midi)])


if __name__ == "__main__":
    main()
