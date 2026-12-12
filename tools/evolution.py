"""Measure the time evolution of held notes from local acoustics.py runs.

No network or rendering. The reference supplies the signal-to-noise mask, so
even extreme notches or silence in a candidate remain in the comparison.
"""
import argparse
from dataclasses import dataclass
import hashlib

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, find_peaks, sosfiltfilt

from acoustics import CACHE, iowa, read_results, spectrum, suffix


@dataclass
class Profile:
    envelope: np.ndarray
    recovery: float
    high: float
    high_snr: float
    side: float
    loss: np.ndarray | None
    split: tuple[float, float] | None = None


def secondary_peak(fs, x, onset, f1):
    """Separation and level of the strongest resolvable neighbouring maximum."""
    y = x[onset+round(.5*fs):onset+round(3.1*fs)]
    if not f1 or len(y) < round(2.6*fs):
        return None
    f, power = spectrum(y, fs)
    peaks, _ = find_peaks(power)
    peaks = peaks[abs(f[peaks]-f1) <= 15]
    if not len(peaks):
        return None
    first = peaks[np.argmax(power[peaks])]
    neighbours = peaks[abs(f[peaks]-f[first]) >= .8]
    if not len(neighbours):
        return None
    second = neighbours[np.argmax(power[neighbours])]
    return f[second]-f[first], 10*np.log10(power[second]/power[first])


def level(x):
    return 10 * np.log10(np.mean(x*x) + 1e-20)


def profile(fs, x, onset, include_loss=False):
    """100 ms RMS bins centred at .1, .2, ... 2.3 s from estimated attack."""
    if len(x) < onset + round(fs*2.4):
        raise ValueError("insufficient sustain")
    x = x[:onset + round(fs*2.45)]
    x = sosfiltfilt(butter(3, 20, "highpass", fs=fs, output="sos"), x, axis=0)

    def window(start, end):
        return slice(onset + round(start*fs), onset + round(end*fs))

    e = np.array([level(x[window(i/10-.05, i/10+.05)]) for i in range(1, 24)])
    e -= e[0]
    tail = e[6:]  # recovery from a local minimum from 0.7 s onwards
    recovery = np.max(tail - np.minimum.accumulate(tail))
    h = sosfiltfilt(butter(5, 2000, "highpass", fs=fs, output="sos"), x, axis=0)
    high = level(h[window(.90, 1.10)])
    noise = level(h[window(-.15, -.05)]) if onset >= round(.15*fs) else np.inf
    l, r = x[window(.02, .20)].T
    loss = None
    if include_loss:
        # Effective decay rate alpha = -ln(A(t)/A(t0)) / (t - t0) in s^-1.
        band = sosfiltfilt(butter(5, (2000, 3200), "bandpass", fs=fs, output="sos"), x, axis=0)
        t = np.array([.1, .4, 1., 2.])
        y = np.array([level(band[window(v-.08, v+.08)]) for v in t])
        loss = (y[0]-y[1:]) * np.log(10) / (20*(t[1:]-.1))
        if onset >= round(.15*fs):
            floor = level(band[window(-.15, -.05)]) + 10
            loss[np.minimum(y[0], y[1:]) < floor] = np.nan
    return Profile(e, recovery, high - level(x[window(.05, .15)]),
                   high - noise, level(l-r) - level(l+r), loss)


def load(name, row, reference, include_loss, peaks):
    if reference:
        fs, x, digest = iowa(row["key"], row["dynamic"], False)
    else:
        path = CACHE / name / f"{int(row['midi'])}-{int(row['velocity'])}.wav"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        fs, data = wavfile.read(path)
        if data.dtype.kind != "i" or data.shape != (5*fs, 2):
            raise ValueError(f"invalid PCM format for {path}")
        x = data.astype(float) / (2**(8*data.itemsize-1))
    if digest != row["sha256"]:
        raise ValueError(f"file changed since measurement for {name} {row['key']}")
    result = profile(fs, x, round(fs*row["onset_s"]), include_loss)
    if peaks and row["midi"] >= 65 and row["dynamic"] == "mf":
        result.split = secondary_peak(fs, x, round(fs*row["onset_s"]), row["f1_hz"])
    if reference and include_loss and row["onset_s"] < .15:
        result.loss[:] = np.nan
    return result


def report(names, appendix, details, include_loss, peaks):
    reference = {}
    for row in read_results("iowa" + appendix):
        if (row["midi"] >= 105 or row["cents"] is None or abs(row["cents"]) > 55
                or row["key"].startswith("B")):
            continue
        index = (row["key"], row["dynamic"])
        reference[index] = load("iowa", row, True, include_loss, peaks)
    for label in names:
        name = suffix(label, False) + appendix
        model = {(row["key"], row["dynamic"]): row for row in read_results(name)}
        print(f"\n{name}  dB relative to 50-150 ms, side relative to mid")
        metrics = []
        if peaks:
            print("mf: secondary maximum, 0.5 to 3.1 s     Hz/dB ref | Hz/dB syn")
        elif include_loss:
            print("ff: 2-3.2 kHz effective decay rates [1/s] from 0.1 s to 0.4/1/2 s   ref | syn")
        elif details:
            print("note    300ms ref/syn  500ms ref/syn  recovery ref/syn   HF1s ref/syn   S/M ref/syn")
        for index, ref in reference.items():
            row = model[index]
            syn = load(name, row, False, include_loss, peaks)
            high_ok = ref.high_snr >= 10 and row["midi"] < 88
            h1, h2 = (ref.high, syn.high) if high_ok else (np.nan, np.nan)
            e = syn.envelope - ref.envelope
            metrics.append([row["midi"], ref.envelope[2], syn.envelope[2], abs(e[2]),
                            np.mean(abs(e[1:7])), np.mean(abs(e[7:])), ref.recovery,
                            syn.recovery, abs(syn.recovery-ref.recovery), h1, h2, abs(h2-h1),
                            ref.side, syn.side, abs(syn.side-ref.side)])
            if peaks:
                if row["dynamic"] == "mf" and row["midi"] >= 65:
                    def show(s):
                        return f"{s[0]:+6.2f}/{s[1]:5.1f}" if s else "     missing"
                    print(f"{row['key']:6s} {show(ref.split)} | {show(syn.split)}")
            elif include_loss:
                if row["dynamic"] == "ff" and row["midi"] < 88:
                    usable = np.where(np.isfinite(ref.loss), syn.loss, np.nan)
                    print(f"{row['key']:6s} {ref.loss.round(2)} | {usable.round(2)}")
            elif details:
                print(f"{''.join(index):6s} {ref.envelope[2]:6.1f}/{syn.envelope[2]:6.1f}"
                      f" {ref.envelope[4]:6.1f}/{syn.envelope[4]:6.1f}"
                      f"      {ref.recovery:6.1f}/{syn.recovery:6.1f}"
                      f"   {h1:6.1f}/{h2:6.1f} {ref.side:6.1f}/{syn.side:6.1f}")
        print("MIDI    n   300ms ref/syn/MAE  MAE early/late   recovery ref/syn/MAE"
              "  HF1s n ref/syn/MAE    S/M ref/syn/MAE")
        a = np.array(metrics)
        for lo, hi in ((21, 47), (48, 71), (72, 87), (88, 104), (21, 104)):
            cells = a[(a[:, 0] >= lo) & (a[:, 0] <= hi)]
            if not len(cells):
                continue
            summary = [np.mean(c[np.isfinite(c)]) if np.any(np.isfinite(c)) else np.nan
                       for c in cells[:, 1:].T]
            def fmt(start, end):
                return "/".join(f"{v:5.1f}" for v in summary[start:end])
            print(f"{lo:2d}-{hi:<3d} {len(cells):2d}  {fmt(0, 3)}   {fmt(3, 5)}"
                  f"      {fmt(5, 8)}  {np.isfinite(cells[:, 9]).sum():2d} {fmt(8, 11)}"
                  f"  {fmt(11, 14)}")


def self_test():
    # No notches in this exponential. The side channel is exactly half the mid.
    for fs in (44100, 48000):
        t = np.arange(4*fs) / fs
        s = np.sin(2*np.pi*3000*t) * 10**(-12*t/20)
        result = profile(fs, np.column_stack([s, s/3]), 0, True)
        np.testing.assert_allclose(result.envelope, -1.2*np.arange(23), atol=.001)
        np.testing.assert_allclose(result.loss, 12*np.log(10)/20, atol=.001)
        tones = np.sin(2*np.pi*t*440) + .5*np.sin(2*np.pi*t*442)
        peaks = secondary_peak(fs, np.column_stack([tones, tones]), 0, 440)
        np.testing.assert_allclose(peaks, [2, -20*np.log10(2)], atol=.1)
        assert result.recovery == 0 and abs(result.side + 20*np.log10(2)) < .001
        assert not np.isfinite(result.high_snr)
        s[(t > 1.15) & (t < 1.25)] *= .1
        assert 18 < profile(fs, np.column_stack([s, s]), 0).recovery < 19
    print("evolution self-test passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--validation", action="store_true")
    subset.add_argument("--test-set", action="store_true")
    display = parser.add_mutually_exclusive_group()
    display.add_argument("--details", action="store_true")
    display.add_argument("--loss", action="store_true")
    display.add_argument("--peaks", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif not args.names:
        parser.error("provide one or more local run names")
    else:
        report(args.names, "-validation" if args.validation else "-test" if args.test_set else "",
               args.details, args.loss, args.peaks)
