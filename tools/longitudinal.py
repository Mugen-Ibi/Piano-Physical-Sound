"""Power near resolved sums of transverse partial frequencies, relative to note power.

The diagnostic is a proxy for longitudinal excitation. Coincident duplex or room
modes, tuning errors in extrapolated high partials, and attack noise can also
contribute. These bands neither isolate axial free modes nor prove a mechanism.
No fetching or rendering is performed. Only compare models within one report:
the available orders are intersected across all sources for each note.

Use 60..660 ms, a Blackman-Harris window and the 20 Hz to 16 kHz power summed
over both channels. Each frequency follows that take's own measured f1 and B.
Keep 2*f_n and f_n+f_(n+1) separately for n=1..39 up to 5.9 kHz. Bands extend
+/- max(5 Hz, 0.2% of centre) so a shift of 1 Hz stays inside the band.
Reject a whole band if its edge lies within max(9 Hz, 0.6% of centre) of
ANY predicted transverse partial, including higher stretched harmonics.
The reference's summed band power must exceed its pre-onset noise (-100..-20
ms, same masks and window-energy normalization) by 10 dB. The short background
window estimates a local floor only. No synth-dependent SNR gate is applied.
"""
import argparse
import hashlib
from io import BytesIO

import numpy as np
from scipy.io import wavfile
from scipy.signal.windows import blackmanharris

from acoustics import CACHE, iowa, read_results, suffix


def targets(row):
    f1, b = row["f1_hz"], row["B"]
    k = np.arange(1, int(6100 / f1) + 2)
    partials = f1 * k * np.sqrt((1 + b*k*k) / (1 + b))
    result = {}
    for i in range(min(39, len(partials) - 1)):
        for offset in (0, 1):
            centre = partials[i] + partials[i + offset]
            radius = max(5., .002 * centre)
            if centre + radius <= 5900 and min(abs(partials-centre)) > radius + max(9., .006*centre):
                result[i+1, offset] = (centre-radius, centre+radius)
    return result


def powers(x, fs, bands):
    """Window-normalized power in each band, plus total power for the same clip."""
    win = blackmanharris(len(x))
    nfft = 131072
    if not len(x) or len(x) > nfft:
        raise ValueError("invalid analysis window")
    p = abs(np.fft.rfft(x*win[:, None], nfft, axis=0))**2
    power = 2*p.sum(axis=1)/(nfft*np.dot(win, win))
    hz = np.fft.rfftfreq(nfft, 1/fs)
    left, right = np.searchsorted(hz, np.array(bands)).T
    # Sum each interval directly to avoid cancellation far below the fundamental.
    bins = np.array([power[i:j].sum() for i, j in zip(left, right, strict=True)])
    return bins, power[(hz >= 20) & (hz < 16000)].sum()


def load(name, tag, row):
    if name == "iowa":
        fs, x, sha = iowa(row["key"], row["dynamic"], False)
    else:
        path = CACHE / (name+tag) / f"{int(row['midi'])}-{int(row['velocity'])}.wav"
        raw = path.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        fs, pcm = wavfile.read(BytesIO(raw))
        if fs != 48000 or pcm.shape != (5*fs, 2) or pcm.dtype != np.int32:
            raise ValueError(f"unexpected tone format in {path}")
        x = pcm.astype(float)/2**31
    if sha != row["sha256"]:
        raise ValueError(f"digest mismatch for {name+tag} {row['key']} {row['dynamic']}")
    return fs, x, round(fs*row["onset_s"])


def evaluate(names, tags):
    attempts, records = [], []
    for tag in tags:
        tables = [read_results(model + tag) for model in names]
        for rows in zip(*tables, strict=True):
            key, dyn = int(rows[0]["midi"]), rows[0]["dynamic"]
            if not 21 <= key <= 61:
                continue
            if any((r["midi"], r["dynamic"], r["velocity"]) !=
                   (key, dyn, rows[0]["velocity"]) for r in rows):
                raise ValueError("tables are out of alignment")
            attempts.append((key, dyn))
            if any(not r["B"] or not r["f1_hz"] or abs(r["cents"]) > 55 for r in rows):
                continue
            masks = [targets(r) for r in rows]
            common = sorted(set.intersection(*(set(m) for m in masks)))
            if not common:
                continue
            relative = []
            for name, row, mask in zip(names, rows, masks, strict=True):
                fs, x, start = load(name, tag, row)
                bands = [mask[order] for order in common]
                clip = x[start+round(.06*fs):start+round(.66*fs)]
                if len(clip) != round(.6*fs):
                    raise ValueError("insufficient sustain")
                p, total = powers(clip, fs, bands)
                if name == "iowa":
                    bg = None
                    if start >= round(.10*fs):
                        bg, _ = powers(x[start-round(.10*fs):start-round(.02*fs)], fs, bands)
                    reference = p
                if not total > 0:
                    raise ValueError("silent tone")
                relative.append(p / total)
            for offset in (0, 1):
                choose = np.array([j == offset for _, j in common])
                if not np.any(choose):
                    continue
                clean = bg is not None and reference[choose].sum() >= 10 * bg[choose].sum()
                values = 10*np.log10(np.array(relative)[:, choose].sum(axis=1) + 1e-20)
                records.append((key, dyn, offset, choose.sum(), clean, values))
    return attempts, records


def report(names, tags, details):
    attempts, records = evaluate(names, tags)
    print("Resolved sum bands, dB relative to 20-16000 Hz, 60-660 ms")
    print("Rows count notes (key x dynamic), orders count retained bands across usable notes.")
    print("Usable = measured f1 and B, within 55 cents, shared bands, reference >= pre-onset + 10 dB.")
    print("Proxy only: upper partial extrapolation, room and attack components can bias results.")
    print("MIDI layer usable/resolved/attempted orders | medians", *names, "| paired MAE", *names[1:])
    for offset in (0, 1):
        print("2*f(n)" if offset == 0 else "f(n)+f(n+1)")
        for lo, hi in [(21, 40), (41, 61), (21, 61)]:
            for layer in ("pp", "mf", "ff", "all"):
                def selected(key, dyn):
                    return lo <= key <= hi and (layer == "all" or dyn == layer)

                n = sum(selected(k, d) for k, d in attempts)
                if not n:
                    continue
                resolved = [r for r in records if r[2] == offset and selected(*r[:2])]
                kept = [r for r in resolved if r[4]]
                print(f"{lo}-{hi} {layer} {len(kept)}/{len(resolved)}/{n} {sum(r[3] for r in kept)}", end="")
                if kept:
                    x = np.stack([r[5] for r in kept])
                    print(" |", *np.median(x, axis=0).round(2),
                          "|", *np.mean(abs(x[:, 1:] - x[:, :1]), axis=0).round(2))
                else:
                    print(" | - | -")
    if details:
        print("key layer offset orders usable", *names)
        for key, dyn, offset, count, clean, scores in sorted(records, key=lambda r: r[:3]):
            print(key, dyn, offset, count, int(clean), *scores.round(2))


def self_test():
    fs = 48000
    t = np.arange(round(.60*fs))/fs
    row = dict(f1_hz=55., B=.00015)
    masks = targets(row)
    n = np.arange(1, 108)
    partials = row["f1_hz"]*n*np.sqrt((1+row["B"]*n*n)/(1+row["B"]))
    x = sum(np.sin(2*np.pi*f*t) for f in partials)
    p, total = powers(x[:, None], fs, list(masks.values()))
    leak = 10*np.log10(p.sum()/total)
    if leak > -75 or not masks:
        raise ValueError("transverse leakage")
    for offset in (0, 1):
        band = next(b for (_, j), b in masks.items() if j == offset)
        for shift in (-1, 0, 1):
            y = np.sin(2*np.pi*(np.mean(band)+shift)*t)
            p, total = powers(y[:, None], fs, [band])
            if p[0]/total < .99:
                raise ValueError("missed a detuned sum tone")
    print(f"transverse leakage {leak:.1f} dB, 6 centre/offset checks passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("labels", nargs="*")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--test-set", action="store_true")
    group.add_argument("--reserve", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
    elif args.labels:
        models = ["iowa", *(suffix(name, False) for name in args.labels)]
        groups = ["-reserve"] if args.reserve else ["-test"] if args.test_set else ["", "-validation"]
        report(models, groups, args.details)
    else:
        parser.error("supply model names or --self-test")
