"""Compare attack energy by band using cached acoustics.py recordings and renders."""
import argparse
import hashlib

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

from acoustics import CACHE, iowa, read_results, suffix


BANDS = ("wide", "sub", "mid", "high")
EDGES = (0, 4, 12, 25, 50)


def measure(fs, x, onset, midi):
    """Level relative to 20–200 ms, and margin over recorded pre-attack noise."""
    if onset < 0 or onset + round(.3*fs) > len(x):
        raise ValueError("insufficient attack data")
    lead = round(.15*fs)
    start = max(0, onset - lead)
    x = np.pad(x[start:onset + round(.3*fs)], ((lead - onset + start, 0), (0, 0)))

    def band(order, cut, kind="bandpass"):
        return sosfiltfilt(butter(order, cut, kind, fs=fs, output="sos"), x, axis=0)

    def level(y, a, b):
        segment = y[lead + round(fs*a/1000):lead + round(fs*b/1000)]
        return 10*np.log10(np.mean(segment**2) + 1e-20)

    f = 440*2**((midi - 69)/12)
    wide = band(4, 55, "highpass")
    body = level(wide, 20, 200)
    if not np.isfinite(body) or body < -180:
        raise ValueError("invalid or silent tone")
    levels, margins = [], []
    for y in (wide, band(6, (50, .65*f)), band(6, (1800, 5500)), band(6, (6000, 11500))):
        early = np.array([level(y, a, b) for a, b in zip(EDGES, EDGES[1:])])
        noise = level(y, -100, -30) if onset >= round(.10*fs) else np.inf
        levels.append(early - body)
        margins.append(early - noise)
    return np.array(levels), np.array(margins)


def load(name, row, reference=False):
    midi = int(row["midi"])
    if reference:
        fs, x, digest = iowa(row["key"], row["dynamic"], False)
    else:
        path = CACHE / name / f"{midi}-{int(row['velocity'])}.wav"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        fs, data = wavfile.read(path)
        if data.dtype.kind != "i" or data.shape != (5*fs, 2):
            raise ValueError(f"invalid PCM format for {path}")
        x = data.astype(float) / 2**(8*data.itemsize - 1)
    if digest != row["sha256"]:
        raise ValueError(f"file changed since measurement for {name} {row['key']}")
    return measure(fs, x, round(fs*row["onset_s"]), midi)


def report(names, appendix, details):
    def index(row):
        return row["midi"], row["key"], row["velocity"], row["dynamic"]

    reference = {index(r): load("iowa", r, True) for r in read_results("iowa" + appendix)
                 if 45 <= r["midi"] <= 104 and r["cents"] is not None and abs(r["cents"]) <= 55}
    if not reference:
        raise ValueError("no reference notes in range")
    for label in names:
        name = suffix(label, False) + appendix
        model = {index(r): r for r in read_results(name)}
        print(f"\n{name}   {len(reference)} attacks   dB relative to 20-200 ms")
        errors, reliable = [], []
        if details:
            print("note   band    0-4 ms ref/syn    4-12 ms       12-25 ms       25-50 ms")
        for key, (ref, margin) in reference.items():
            syn, _ = load(name, model[key])
            errors.append(abs(syn - ref))
            reliable.append(margin >= 10)
            if details:
                for band, a, b in zip(BANDS, ref, syn):
                    pairs = "  ".join(f"{u:6.1f}/{v:5.1f}" for u, v in zip(a, b))
                    print(f"{key[1]+key[3]:6s} {band:6s} {pairs}")
        print("MAE    0-4 ms  4-12 ms  12-25 ms  25-50 ms    all    ref>=noise+10dB (cells)")
        for band, e, mask in zip(BANDS, np.stack(errors, axis=1), np.stack(reliable, axis=1)):
            usable = np.mean(e[mask]) if mask.any() else np.nan
            first, second, third, last = e.mean(axis=0)
            print(f"{band:5s} {first:7.2f} {second:8.2f}"
                  f" {third:9.2f} {last:9.2f} {e.mean():7.2f}"
                  f" {usable:10.2f}      {mask.sum()}/{mask.size}")


def self_test():
    for fs in (44100, 48000):
        t = np.arange(fs)/fs
        for j, freq in enumerate((1000, 250, 3000, 8000)):
            y = np.sin(2*np.pi*freq*t)
            x = np.column_stack([y, -y])
            a, _ = measure(fs, x, fs//2, 81)
            np.testing.assert_allclose(a[j], 0, atol=.04)
            b, _ = measure(fs, .025*x, fs//2, 81)
            np.testing.assert_allclose(a[j], b[j], atol=1e-5)
        x[:fs//4] = 0
        x[fs//4:fs//4+round(.012*fs)] *= .25
        a, _ = measure(fs, x, fs//4, 81)
        np.testing.assert_allclose(a[0], [-12.04, -12.04, 0, 0], atol=.12)
    print("onset self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--validation", action="store_true")
    subset.add_argument("--test-set", action="store_true")
    parser.add_argument("--details", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.names:
        report(args.names, "-validation" if args.validation else "-test" if args.test_set else "",
               args.details)
    else:
        parser.error("provide one or more local run names")
