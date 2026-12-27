"""R50 exploratory low register transients, existing MAPS dev only."""

import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, resample_poly, sosfiltfilt, sosfreqz

from research.experiments.strike48 import cohort as h, listen

ROOT = h.p.ROOT / "artifacts/rd07/strike48/a1"
PIN = "13d27858e122fbf95b16fabe8674c35ae95bc139da9cda143cd94541f8c9c1c9"
LOW = butter(12, [30, 125], fs=8000, btype="bandpass", output="sos")


def db(x):
    return round(float(10 * np.log10(np.mean(x**2) + 1e-25)), 2)


def clip(x, ms, a=0, b=180):
    return x[round(8 * (ms + a)):round(8 * (ms + b))]


def spectrum(x):
    win = np.hanning(len(x))[:, None]
    p = abs(np.fft.rfft(win * x, 8000, axis=0)) ** 2
    return 2 * p.mean(axis=1) / (8000 * np.sum(win**2))


def band(p, lo, hi):
    q = p[lo:hi]
    return [lo + int(q.argmax()), round(float(10 * np.log10(q.sum() + 1e-25)), 2)]


def cosine(x, y):
    return round(float(np.sum(x * y) / np.sqrt(np.sum(x**2) * np.sum(y**2) + 1e-40)), 3)


def match(low, first, second):
    ref = clip(low, first)
    return max((cosine(ref, clip(low, second + j / 8)), j / 8) for j in range(-160, 161))


def event(y, low, at, key):
    z = clip(low, at)
    p = spectrum(clip(y, at))
    width = [db(clip(low, at + i, -20, 20)) for i in range(0, 181, 5)]
    f0 = round(440 * 2 ** ((key - 69) / 12))
    d = dict(post=db(z), peak_ms=int(np.argmax(width)) * 5, peak_db=max(width),
             lr=cosine(z[:, 0], z[:, 1]), peak=band(p, 30, 125)[0],
             split=[band(p, a, b) for a, b in [(30, 75), (75, 125), (125, 155), (155, 240)]])
    d["share_90_110"] = round(float(p[90:111].sum() / p[30:125].sum()), 3)
    gain = abs(sosfreqz(LOW, worN=[f0], fs=8000)[1][0])
    d["main_gain"] = round(float(40 * np.log10(gain)), 1)
    # 100 ms Hann windows, 40 ms stride. Preserve the dominant sub-band and the fundamental separately.
    d["ridge"] = []
    for i in range(-80, 201, 40):
        q = spectrum(clip(y, at + i, -50, 50))
        d["ridge"].append([i, *band(q, 30, 125), *band(q, 125, 240), *band(q, f0 - 20, f0 + 21)])
    return d


def analyze(row, perf, gesture, x, rate, source, pair):
    y = resample_poly(x.astype(float), 8000, rate, axis=0)
    low = sosfiltfilt(LOW, y, axis=0)
    narrow = sosfiltfilt(butter(8, [35, 110], fs=8000, btype="bandpass", output="sos"), y, axis=0)
    high = sosfiltfilt(butter(6, [3000, 9000], fs=rate, btype="bandpass", output="sos"), x, axis=0)
    on0 = perf.notes[0][0] * 1000
    floor = db(clip(low, on0, -450, -270))
    data = []
    if pair is not None:
        norm = resample_poly(pair, 1, 6, axis=0)
        view = sosfiltfilt(LOW, norm, axis=0)
        origin = on0 - 40 + row["offsets_ms"][int(source == "a1")]
    for i, (on, off, k, v) in enumerate(perf.notes[:2]):
        t = off * 1000
        d = event(y, low, t, k)
        d.update(id=row["id"][10:-9], key=k, vel=v, source=source, n=i + 1, ms=round(t, 2),
                 floor=floor, attack=db(x[round(on * rate):round((on + .16) * rate)]))
        d["narrow"] = db(clip(narrow, t))
        d["attack_peak"] = band(spectrum(clip(y, on * 1000)), 30, 125)[0]
        centers = [(j, round((off + j / 1000) * rate)) for j in range(-40, 181, 5)]
        radius = round(.005 * rate)
        d["high"] = max((db(high[c - radius:c + radius]), j) for j, c in centers)
        if row["style"] != "ST":
            d["pre_peak"] = band(spectrum(clip(y, t, -200, -20)), 30, 125)[0]
            d["narrow_rise"] = round(d["narrow"] - db(clip(narrow, t, -200, -20)), 2)
            d["pre"] = db(clip(low, t, -200, -20))
            d["rise"] = round(d["post"] - d["pre"], 2)
        if pair is not None:
            d["view"] = db(clip(view, t - origin))
            p = spectrum(clip(norm, t - origin))
            d["norm_bands"] = [band(p, a, b) for a, b in [(30, 75), (90, 111), (125, 155), (170, 220)]]
            if i:
                d["match"] = match(low, first, t)
                d["pre_match"] = match(low, first - 200, t - 200)
            first = t
        if row["pedal"] and row["style"] != "RE":
            up = next(e.frame / 48 for e in gesture[1] if e.kind == 3 and e.number == 64 and e.value == 0)
            d["up_ms"] = round(up - t, 2)
            d["pedal"] = event(y, low, up, k)
        data.append(d)
    return data


def summarize(data):
    def counts(rows):
        return [sum(95 <= d.get(k, 0) <= 105 for d in rows) for k in ("attack_peak", "pre_peak", "peak")]

    for style in ("NO", "ST", "RE"):
        for pedal in ("S0", "S1"):
            rows = [d for d in data if d["source"] == "wav" and d["n"] == 1 and d["key"] <= 81
                    and d["id"].startswith(style) and pedal in d["id"]]
            print(style, pedal, len(rows), counts(rows), "ms", np.median([d["peak_ms"] for d in rows]))
            if style != "ST":
                print("rise", np.median([d["rise"] for d in rows]))
    for n in (1, 2):
        real, synth = [{d["id"]: d for d in data if d["n"] == n and "view" in d and d["source"] == source}
                       for source in ("wav", "a1")]
        for series in (real, synth):
            print(n, counts(series.values()), np.median([d["share_90_110"] for d in series.values()]))
        upper = []
        for name, d in real.items():
            a = synth[name]
            delta = [round(x[1] - y[1], 2) for x, y in zip(d["norm_bands"], a["norm_bands"], strict=True)]
            print(name, n, round(d["view"] - a["view"], 2), delta)
            if d["key"] >= 63:
                upper.append(delta)
        print("M63+", len(upper), np.median(upper, axis=0), np.sum(np.array(upper) > 0, axis=0))


def run():
    h.require(h.p.digest(ROOT / "done.json") == PIN, "Different source")
    tracks = h.read(ROOT / "done.json")["result"]["tracks"]
    data = []
    for r in h.panels()["r32"]["rows"]:
        if r["style"] not in ("RE", "NO", "ST") or not 54 <= r["keys"][0] <= 96:
            continue
        perf, wav, gesture = h.performance(r)
        real = synth = None
        if r["style"] == "RE":
            path = ROOT / (r["id"] + ".npy")
            h.require(h.p.digest(path) == tracks[r["id"]], "Changed synthesis")
            real, synth = listen.pair(ROOT, r, "first")
            data.extend(analyze(r, perf, gesture, np.load(path, allow_pickle=False), 48000, "a1", synth))
        data.extend(analyze(r, perf, gesture, *sf.read(wav), "wav", real))
    h.require(len(data) == 158 and sum("view" in d for d in data) == 68, "Changed subset")
    out = Path(sys.argv[1])
    h.p.write_new(out, data)
    summarize(data)
    print(len(data), h.p.digest(out))


if __name__ == "__main__":
    run()
