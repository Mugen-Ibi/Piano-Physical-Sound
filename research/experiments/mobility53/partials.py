"""R53g. Apparent pitch, narrowband level and driving-point mobility on the same note."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.bridge53 import model
from research.experiments.listening import performances as m

h, p, require = m.h, m.p, m.require
NAMES = ("control", "unload", "wire", "matched", "quarter", "other")
HERE = Path(__file__).resolve().parent
WINDOWS = (-0.39, 0.06, 0.62, 1.40)


def mobility(key, frequency, stretch=1.0):
    # Independent harmonic response of the uncoupled rectangular plate.
    k = key - 21
    x, y = (
        (0.17 + 0.22 * k / 19, 0.32 + 0.11 * k / 19)
        if k < 20
        else (0.23 + 0.65 * (k - 20) / 67, 0.59 - 0.24 * (k - 20) / 67)
    )
    i, j = np.mgrid[1:19, 1:13]
    hz = 0.25 * np.pi * 1.39 * 0.91 * 19.5 * stretch * ((i / 1.39) ** 2 + (j / 0.91) ** 2)
    keep = hz <= 2000
    require(keep.sum() == (92 if stretch == 1.0 else 96), "Plate count")
    b = 2.0 / 3.0 * np.sin(np.pi * i[keep] * x) * np.sin(np.pi * j[keep] * y)
    omega = 2 * np.pi * hz[keep]
    w = 2 * np.pi * frequency
    value = np.sum(1j * w * b * b / (omega**2 - w * w + 1j * w * 0.02 * omega))
    require(np.isfinite(value) and value.real >= 0.0, "Mobility")
    return [float(value.real), float(value.imag)]


def spectrum(x, fs, t):
    left = round(t * fs)
    n = round(0.28 * fs)
    a = x[left : left + n]
    require(left >= 0 and a.shape == (n, 2), "Window")
    weights = np.hanning(n)
    s = np.fft.rfft(a * (weights / weights.sum())[:, None], 4 * fs, axis=0)
    return np.mean(abs(s) ** 2, axis=1)


def peak(spec, center):
    lo = int(np.ceil(4 * center * 0.955))
    hi = int(np.floor(4 * center * 1.045))
    k = lo + int(np.argmax(spec[lo : hi + 1]))
    a, b, c = np.log(np.maximum(spec[k - 1 : k + 2], 1e-30))
    d = a - 2 * b + c
    offset = 0.5 * (a - c) / d if d < 0 else 0.0
    return float((k + np.clip(offset, -0.5, 0.5)) / 4), bool(k in (lo, hi)), bool(spec[k] < 1e-24)


def measure(x, fs, t, key):
    spectra = [spectrum(x, fs, t + v) for v in WINDOWS]
    base = 440.0 * 2 ** ((key - 69) / 12)
    for j in (1, 2, 3):
        f, edge, zero = zip(*(peak(s, base * j) for s in spectra[1:]), strict=True)
        a, b = int(np.ceil(4 * (f[0] - 6))), int(np.floor(4 * (f[0] + 6)))
        levels = 10 * np.log10(np.maximum([np.sum(s[a : b + 1]) for s in spectra], 1e-24))
        yield {
            "hz": list(f),
            "edge": list(edge),
            "zero": list(zero),
            "change": (levels[2:] - levels[1]).tolist(),
            "snr": (levels[1:] - levels[0]).tolist(),
        }


def one(row, trials):
    perf, wav, gesture = h.performance(row)
    on, off, key, _ = perf.notes[0]
    sr, x = h.m.fs.read(wav, seconds=4)
    a, b = row["offsets_ms"]
    require(off - on > WINDOWS[-1] + 0.28 + 0.001 * max(a, b), "Release")
    z = {"real": list(measure(h.c.highpass(sr, x), sr, on + 0.001 * a, key))}
    for name, (mapping, batch, _) in trials.items():
        d = mapping[row["id"]]
        require(all(d[k] == row[k] for k in ("midi", "real", "keys", "velocities", "pedal", "flags")), "Pair")
        # R53g1 stopped before saving data. Exactly one key triggered the M1
        # onset 2 ms later in these builds. Keep the fixed anchor as well.
        shifted = row["id"] == "MAPS_ISOL_NO_P_S0_M45_ENSTDkCl" and name in ("matched", "unload")
        require(d["offsets_ms"] == [a, b + 2 * int(shifted)], "Unexpected timing")
        digest, y = batch.performance(*gesture)
        require(digest == d["synth"], "Changed render")
        wave = h.c.highpass(h.pcm.RATE, y)
        z[name] = list(measure(wave, h.pcm.RATE, on + 0.001 * d["offsets_ms"][1], key))
        if shifted:
            z[name + "_fixed"] = list(measure(wave, h.pcm.RATE, on + 0.001 * b, key))
    out = []
    for j in range(3):
        freq = z["control"][j]["hz"][0]
        nominal = 440 * 2 ** ((key - 69) / 12) * (j + 1)
        out.append(
            {
                "order": j + 1,
                "nominal": nominal,
                "atNominal": mobility(key, nominal),
                "atPeak": mobility(key, freq),
                "shifted": mobility(key, freq, 0.97),
                "cases": {n: q[j] for n, q in z.items()},
            }
        )
    return {"id": row["id"], "key": key, "flags": row["flags"], "tones": out}


def verify_spectrum():
    for fs in (44100, 48000):
        tone = np.arange(3 * fs) / fs
        step = [440.1, 880.54, 1320.82]
        sig = sum(np.sin(2 * np.pi * tone * f) for f in step) * np.exp(-tone)
        data = list(measure(np.column_stack((sig, -sig)), fs, 0.5, 69))
        for k, c in enumerate(data):
            require(max(abs(np.asarray(c["hz"]) - step[k])) < 0.005, "Peak calibration")
            target = (-20 / np.log(10)) * (np.asarray(WINDOWS[2:]) - WINDOWS[1])
            require(max(abs(np.asarray(c["change"]) - target)) < 0.005, "Decay calibration")


def run(root, out):
    verify_spectrum()
    trials = {n: m.selected(root, model.SUITE, n) for n in NAMES}
    parent = h.panels()["r32"]["rows"]
    require(list(trials["control"][0].values()) == parent, "Parent")
    rows = [r for r in parent if r["style"] == "NO" and r["keys"][0] <= 84]
    require(len(rows) == 66, "Panel")
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(lambda r: one(r, trials), rows))
    inputs = {n: trials[n][2] for n in trials}
    require(inputs == {n: m.selected(root, model.SUITE, n)[2] for n in NAMES}, "Identity")
    scripts = (__file__, HERE / "plan.md", m.__file__, model.__file__, h.c.__file__)
    data = {
        "id": "R53g",
        "inputs": inputs,
        "scripts": {Path(q).resolve().relative_to(p.ROOT).as_posix(): p.digest(q) for q in scripts},
        "results": results,
    }
    if not out.exists():
        p.write_new(out, data)
    require(h.read(out) == data, "Rerun")
    print(p.digest(out))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    a = parser.parse_args()
    run(a.root, a.out)
