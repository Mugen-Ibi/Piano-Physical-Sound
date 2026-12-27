"""Descriptive probe for the first three strikes of the 28 development RE recordings."""
import csv
import io
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

from research.experiments.strike48 import listen

ROOT = Path("artifacts/rd07/strike48/a1")
OUT = Path("artifacts/rd07/sustain48")


def db(power):
    return 10 * np.log10(np.maximum(power, 1e-24))


def measure(x, sr, times, key):
    def frame(start, length):
        left = round(start * sr)
        y = x[left:left + round(length * sr)]
        assert left >= 0 and len(y) == round(length * sr)
        win = np.hanning(len(y))
        return y * (win / win.sum())[:, None]

    def spectrum(start, length):
        y = frame(start, length)
        return np.mean(abs(np.fft.rfft(y, sr * 4, axis=0)) ** 2, axis=1)

    first = times[0]
    power = spectrum(first + .06, .58)
    bg = spectrum(first - .45, .18)
    f = np.arange(len(power)) / 4
    nominal = 440 * 2 ** ((key - 69) / 12)
    base = np.argmax(np.where(abs(f - nominal) < .05 * nominal, power, -1))
    high = np.argmax(np.where((f >= 2000) & (f <= 8000), power, -1))
    order = round(f[high] / f[base])
    stretch = 1200 * np.log2(f[high] / (order * f[base]))
    peaks = find_peaks(power)[0]
    gaps = abs(f[peaks] - f[high])
    near = peaks[(gaps >= 4) & (gaps <= 20)]
    side = near[np.argmax(power[near])] if len(near) else None
    info = dict(base=f[base], base_bg=db(power[base]/bg[base]), high=f[high],
                order=order, cents=stretch, peak_bg=db(power[high]/bg[high]),
                peak_rel=db(power[high]/power.max()),
                gap=f[side]-f[high] if side is not None else np.nan,
                side_db=db(power[side]/power[high]) if side is not None else np.nan,
                side_bg=db(power[side]/bg[side]) if side is not None else np.nan)
    short = np.exp(-2j * np.pi * f[high] * np.arange(round(sr * .06)) / sr)
    n = round(sr * .1)
    osc = np.exp(-2j * np.pi * f[high] * np.arange(n) / sr)
    bins = np.fft.rfftfreq(n, 1 / sr)
    band = (bins >= 2000) & (bins <= 8000)

    def sample(t):
        y = frame(t - .05, .1)
        s = abs(np.fft.rfft(y, axis=0)) ** 2
        z = frame(t - .03, .06)
        return db([np.mean(abs(osc @ y) ** 2), np.mean(s[band].sum(axis=0)), np.mean(abs(short @ z) ** 2)])

    noise = np.median([sample(first - t) for t in (.43, .33, .17, .08)], axis=0)
    for strike, start in enumerate(times[:3], 1):
        assert times[strike] - start > (.65 if strike == 1 else .45)
        levels = np.array([sample(start + k / 100) for k in range(11, 61 if strike == 1 else 41)])
        if strike == 1:
            ref = levels[:10].mean(axis=0)
        for i, kind in enumerate(("peak", "band", "short")):
            a = levels[:30, i]
            t = np.arange(len(a))
            residual = a - np.polyval(np.polyfit(t, a, 1), t)
            maxima = find_peaks(levels[:, i], prominence=1.0)[0]
            period = np.median(np.diff(maxima)) * 10 if len(maxima) >= 2 else np.nan
            yield dict(nmax=len(maxima), period_ms=period, **info, strike=strike, kind=kind, early=a[:10].mean()-ref[i],
                       mid=a[20:].mean()-ref[i], late=levels[-10:, i].mean()-ref[i] if strike == 1 else np.nan,
                       min_bg=a.min()-noise[i], late_bg=levels[-10:, i].mean()-noise[i],
                       ripple=residual.std(), rise=np.maximum(np.diff(a), 0).sum())


def collect():
    rows = [r for r in listen.sources(ROOT) if r["style"] == "RE"]
    listen.split(rows)
    for r in rows:
        perf, wav, _ = listen.h.performance(r)
        assert perf.split == "dev"
        key = perf.notes[0][2]
        starts = np.array([n[0] for n in perf.notes])
        for i, source in enumerate(("real", "synth")):
            sr, x = (listen.h.m.fs.read(wav, seconds=4) if i == 0 else
                     (48000, np.load(ROOT / (r["id"] + ".npy"), allow_pickle=False).astype(float)))
            for data in measure(x, sr, starts + r["offsets_ms"][i] / 1000, key):
                yield dict(id=listen.name(r), panel="omit" if r["flags"] or listen.name(r) in listen.OLD
                           else ("S1" if "_S1_" in r["id"] else "S0"), source=source, **data)


def summarize(result):
    for panel in ("S1", "S0", "matched"):
        for kind in ("peak", "band", "short"):
            chosen = [r for r in result if r["kind"] == kind and r["panel"] == ("S1" if panel == "matched" else panel)]
            groups = [chosen[i:i + 6] for i in range(0, len(chosen), 6)]
            assert len(groups) == 12
            if panel == "matched":
                groups = [g for g in groups if 2 <= g[0]["order"] == g[3]["order"] <= 4]

            def values(field):
                return np.array([[r[field] for r in g] for g in groups]).reshape(-1, 2, 3)

            ripple = values("ripple")
            print(panel, kind, len(groups), "real/synth medians by strike", np.median(ripple, 0).round(3).tolist(),
                  "real larger", (ripple[:, 0] > ripple[:, 1]).sum(0),
                  "span", np.median(np.ptp(ripple, axis=2), 0).round(3))
            if kind == "peak":
                for field in ("mid", "late", "rise"):
                    print(field, np.median(values(field)[:, :, 0], 0).round(3))
                for minimum in (4, 6):
                    print("nearby", minimum, ((abs(values("gap")) >= minimum) &
                          (values("side_db") >= -10))[:, :, 0].sum(0))


if __name__ == "__main__":
    result = list(collect())
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "metrics.csv"
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=result[0])
    writer.writeheader()
    writer.writerows(result)
    payload = buffer.getvalue().encode("utf8")
    if not path.exists():
        with path.open("xb") as output:
            output.write(payload)
    if path.read_bytes() != payload:
        raise ValueError(f"Changed R48 measurements {path.name}")
    summarize(result)
