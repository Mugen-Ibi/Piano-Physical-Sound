"""R107. Distinguish local, distributed and sympathetic transient paths."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, sosfiltfilt

from .simulate import MASKS, RATE, ROOT, field, recordings, sources


WINDOWS = ((0, 8), (8, 25), (25, 60), (60, 120), (120, 400), (3, 48), (40, 120))


def db(power):
    return 10*np.log10(np.maximum(power, 1.e-25))


def limit(x):
    m = np.abs(x)
    d = np.maximum(m - np.float32(.68), 0)
    return np.where(m < .68, x, np.copysign(.68 + .31*d/(.31 + m - .68), x))


def check(a, b):
    for name in ("tones", "chord", "hot"):
        x, y = a[name], b[name]
        if not np.array_equal(x, y):
            raise ValueError(f"zero mask mismatch {name}")
        print(name, x.shape, "identical", b["backend"])


def load(folder):
    take = {}
    reference = np.load(folder/"-1.npz")
    pairs = reference["pairs"]
    probe = None
    for m in MASKS:
        with np.load(folder/f"{m}.npz") as data:
            if not m:
                check(reference, data)
                probe = data["sha"]
            if not (np.array_equal(pairs, data["pairs"]) and data["sha"] == probe
                    and data["backend"] == reference["backend"]):
                raise ValueError("incompatible probes")
            take[m] = (data["tones"], data["chord"], data["hot"])
    for i, name in enumerate(("tones", "chord", "hot")):
        def x(mask):
            return take[mask][i]

        for m in (0, 1, 6, 7):
            delta = np.max(np.abs(limit(x(64+m)) - x(m)))
            limited = np.count_nonzero(np.abs(x(64+m)) >= .68)
            print(name, m, "limited", limited, "max error", delta)
            if not np.isfinite(delta) or delta > 2.e-7 or (name == "hot" and not limited):
                raise ArithmeticError("limiter mismatch")
        for all_off, singles in ((71, (65, 66, 68)), (120, (72, 80, 96)), (127, (120, 71))):
            tail = x(all_off).astype(float) + (len(singles)-1)*x(64).astype(float)
            for m in singles:
                tail -= x(m)
            error = db(np.mean(tail*tail))
            print(name, all_off, "reconstruction dBFS", round(error, 3))
            if error > -110:
                raise ArithmeticError("cannot attribute paths")
    return {tuple(p): {m: x[0][i] for m, x in take.items()} for i, p in enumerate(pairs)}


def filter_tone(x, rate):
    # Preserve a real recording's lead-in. Before a synthetic strike, rest.
    return sosfiltfilt(butter(3, 20, "highpass", fs=rate, output="sos"), x.astype(float), axis=0)


def align(x, rate, f):
    n = round(rate*.004)
    wave = np.hanning(n) * np.exp(-2j*np.pi*f*np.arange(n)/rate)
    a = fftconvolve(x, wave[:, None], mode="same", axes=0)
    amp = np.sqrt(np.sum(abs(a)**2, axis=1))
    peak = np.max(abs(x), axis=1)
    if not min(amp.max(), peak.max()) > 0:
        raise ValueError("empty")
    return int(np.argmax(amp >= .12*amp.max())), int(np.argmax(peak >= .12*peak.max()))


def levels(x, rate, f, on):
    frames = []
    for start, end in WINDOWS:
        at = on + round(start * rate / 1000)
        stop = on + round(end * rate / 1000)
        if at < 0 or stop > len(x):
            raise ValueError("short recording")
        w = np.hanning(stop - at)
        n = 1 << (max(round(rate / 20), len(w)) - 1).bit_length()
        z = np.fft.rfft(x[at:stop].T * w, n=n)
        p = np.sum(abs(z)**2, axis=0) / (n * (w @ w))
        p[0] *= .5
        p[-1] *= .5
        hz = np.fft.rfftfreq(n, 1/rate)
        frames.append((p[abs(hz-f) <= max(.12*f, 160)].sum(),
                       p[(hz >= 810) & (hz <= 1120)].sum(), p.sum()))
    return db(np.array(frames))


def clocks(x, rate, f, detection=None):
    pad = round(.01*rate)
    x = np.pad(x, ((pad, 0), (0, 0)))
    y = filter_tone(x, rate)
    own, legacy = align(y, rate, f)
    fixed = own if detection is None else detection
    delta = round(.002 * rate)
    return np.stack([levels(y, rate, f, t) for t in (fixed, fixed-delta, fixed+delta, legacy)]), own


def measure(bank):
    rows = defaultdict(list)
    offsets = []
    for name, k, v, path, expected in recordings():
        if expected and field.sha(path) != expected:
            raise ValueError("unexpected recording")
        rate, recording = field.read(path)
        f = 440*2**((k-69)/12)
        target, real = clocks(recording, rate, f)
        synth = bank[k, v]
        base, fixed = clocks(synth[0], RATE, f)
        offsets.append((name, (real/rate - .01)*1000, (fixed/RATE - .01)*1000))
        name = dict(BiVib="B1").get(name, name)
        group = name, "100-108" if k >= 100 else "89-99", "f" if v >= 91 else "p-mf"
        for m in (0, 6, 1, 7, 72, 80, 96, 120):
            raw = synth[m]
            y = limit(raw) if m >= 64 else raw
            trial = base if not m else clocks(y, RATE, f, fixed)[0]
            # In dB, compare each band with the same tone's later H1.
            diff = trial - target
            err = diff - diff[:, 3, 0][:, None, None]
            old = diff[3, 5, 2] - diff[3, 6, 2]
            change = (trial - base)[0]
            features = np.r_[np.abs(err[:, :3, 0]).mean(axis=1),
                             np.abs(err[0, :3, 1]).mean(), np.abs(err[0, :3, 2]).mean(),
                             abs(old), change[:3, 0].mean(), change[3:5, 0],
                             err[0, :3, 0], err[0, :3, 1], err[0, 4, 0]]
            if not np.isfinite(features).all():
                raise ValueError("invalid features")
            rows[group, m].append(features)
    for name in sorted(set(a[0] for a in offsets)):
        delays = np.array([a[1:] for a in offsets if a[0] == name])
        print(name, "onset ms (recording, model)", np.round(np.percentile(delays, [0, 50, 100], axis=0), 3))
    return rows


def report(rows):
    print("name,keys,velocity,omit,n,better,mae,early,late,peak,action,wide,old,d0,d60,d120,"
          "f0,f8,f25,n0,n8,n25,f120")
    for (group, m), a in sorted(rows.items()):
        x = np.asarray(a)
        j = np.asarray(rows[group, 0])
        print(*group, m, len(x), int(sum(x[:, 0] < j[:, 0])), *np.round(x.mean(axis=0), 5), sep=",")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("captures", type=Path)
    ap.add_argument("--root", type=Path, default=ROOT)
    arguments = ap.parse_args()
    sources(arguments.root)
    report(measure(load(arguments.captures)))
