from pathlib import Path
import csv
import io

import numpy as np
from scipy.signal import butter, correlate, sosfiltfilt

from research.experiments.strike48 import cohort, listen

ROOT = Path("artifacts/rd07/strike48/a1")
OUT = Path("artifacts/rd07/stop48")
GRID = np.arange(-135, 221, 5)


def bands(x, fs, key, anchor):
    f = 440 * 2 ** ((key - 69) / 12)

    def bp(a, b, order=4):
        return sosfiltfilt(butter(order, [a, b], fs=fs, btype="bandpass", output="sos"), x, axis=0)

    yield "all", x
    yield "main", bp(.8 * f, 1.2 * f)
    yield "high", bp(4000, 10000)
    low = bp(35, min(130, .55 * f) if key >= 54 else 220, 8)
    yield "low", low
    if key <= 45:
        # Pick lag from held first note, then freeze. Difference centered at the timestamp.
        a, b = [round(fs * (anchor + s)) for s in (-.19, -.06)]
        d = min(range(round(.94 * fs / f), round(1.06 * fs / f) + 1),
                key=lambda k: np.mean((low[a:b] - low[a-k:b-k]) ** 2))
        yield "diff", (np.roll(low, d // 2, axis=0) - np.roll(low, d // 2 - d, axis=0)) / np.sqrt(2)


def trace(y, fs, center):
    # 40 ms rectangular energy, every 5 ms
    edges = np.rint(fs * (center + (GRID[:, None] + [-20, 20]) / 1000)).astype(int)
    accum = np.r_[0, np.cumsum(np.mean(y**2, axis=1))]
    return (np.diff(accum[edges]) / np.diff(edges)).ravel()


def db(x):
    return 10 * np.log10(np.maximum(x, 1.e-25))


def measures(row):
    perf, wav, _ = cohort.performance(row)
    assert perf.split == "dev" and perf.style == "RE"
    notes = perf.notes[:2]
    key, velocity = notes[0][2:]
    real = cohort.m.fs.read(wav, seconds=3)
    model = 48000, np.load(ROOT / (row["id"] + ".npy"), allow_pickle=False)[:144000].astype(float)
    for src, (fs, x), shift in zip(("real", "model"), (real, model), row["offsets_ms"], strict=True):
        off = shift / 1000
        signals = dict(bands(cohort.c.highpass(fs, x), fs, key, notes[0][1] + off))
        for j, (start, stop, _, _) in enumerate(notes, 1):
            base = dict(name=listen.name(row), key=key, vel=velocity, pedal=int(row["pedal"]), src=src,
                        n=j, shift=shift, flagged=int(bool(row["flags"])))
            for ref, time in (("off", stop), ("on", start)):
                for band, y in signals.items():
                    values = db(trace(y, fs, time + off))

                    def segment(t, shift_s=0.):
                        i = round(fs * (t + off + .025 + shift_s))
                        return y[i:i + round(.15 * fs)]

                    u, v = (segment(n[int(ref == "off")]) for n in notes)
                    def similarity(delta):
                        a, b = (segment(n[int(ref == "off")], delta) for n in notes)
                        return np.sum(a*b) / np.sqrt(np.sum(a**2) * np.sum(b**2))

                    corr = similarity(0)
                    width = round(.025 * fs)
                    w = u[width:-width]
                    dots = sum(correlate(i, j, mode="valid") for i, j in zip(v.T, w.T, strict=True))
                    powers = np.r_[0, np.cumsum(np.sum(v*v, axis=1))]
                    sims = dots / np.sqrt(np.sum(w*w) * (powers[len(w):] - powers[:-len(w)]))
                    lag = round(1000 * (sims.argmax() - width) / fs, 3)
                    quiet = db(np.mean(y[round(.1*fs):round(.3*fs)]**2))
                    info = dict(ref=ref, band=band, corr=round(corr, 4), best=round(sims.max(), 4),
                                lag=lag, early=round(similarity(-.02), 4), later=round(similarity(.02), 4),
                                quiet=round(quiet, 3))
                    yield base | info | dict(zip(GRID, np.round(values, 3), strict=True))


def metrics(data):
    for row in data:
        low = "diff" if row["key"] <= 45 else "low"
        if row["ref"] != "off" or row["band"] != low:
            continue
        pack = {(d["ref"], d["band"]): d for d in data if all(d[k] == row[k] for k in ("name", "src", "n"))}

        def read(b, lo, hi, ref="off", stat=np.mean):
            return stat([pack[ref, b][t] for t in GRID if lo <= t <= hi])

        def held(b):
            return read(b, -120, -65)

        def late(b):
            return read(b, 175, 215)

        peak = read(low, -30, 165, stat=max)
        attack = read("high", -30, 75, "on", max)
        loud = held("all")
        result = {k: row[k] for k in row if isinstance(k, str)}
        result.update(
            on_corr=pack["on", low]["corr"], on_lag=pack["on", low]["lag"],
            rise=peak-held(low), peak=peak-loud, peak_ms=next(t for t in GRID if -30 <= t <= 165 and row[t] == peak),
            floor=peak-row["quiet"], low_held=held(low)-loud,
            main_drop=late("main")-held("main"), broad_drop=late("all")-loud,
            high_attack=attack-read("all", -30, 75, "on", max),
            high_before=held("high")-loud, high_late=late("high")-loud,
            high_snr=late("high")-pack["off", "high"]["quiet"],
            high_time=next(t for t in GRID if -30 <= t <= 75 and pack["on", "high"][t] == attack),
        )
        yield {k: round(v, 4) if isinstance(v, float) else v for k, v in result.items()}


def save(file, data):
    path = OUT / file
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=data[0])
    writer.writeheader()
    writer.writerows(data)
    payload = buffer.getvalue().encode("utf8")
    if not path.exists():
        with path.open("xb") as output:
            output.write(payload)
    if path.read_bytes() != payload:
        raise ValueError(f"Changed R48 measurements {path.name}")


def summarize(data):
    groups = {
        "upper": lambda k, p, v: k >= 81,
        "mid0": lambda k, p, v: 54 <= k <= 75 and not p,
        "mid1": lambda k, p, v: 54 <= k <= 75 and p,
        "bass0": lambda k, p, v: k <= 45 and not p,
        "bass1": lambda k, p, v: k <= 45 and p,
        "soft": lambda k, p, v: k <= 75 and v == "P",
        "other": lambda k, p, v: k <= 75 and v != "P",
    }
    for group, test in groups.items():
        selected = [r for r in data if not r["flagged"] and test(r["key"], r["pedal"], r["name"][0])]
        for field in list(data[0])[list(data[0]).index("corr"):]:
            x = np.array([r[field] for r in selected]).reshape(-1, 2, 2)
            if field in ("lag", "on_lag"):
                x = abs(x)
            real, model = x.mean(axis=2).T
            result = dict(real=np.median(real), model=np.median(model), paired=np.median(model-real),
                          within=np.median(abs(x[:, 0, 0]-x[:, 0, 1])), min_real=min(real), max_real=max(real),
                          min_model=min(model), max_model=max(model))
            yield dict(group=group, count=len(real), metric=field) | {k: round(v, 4) for k, v in result.items()}


if __name__ == "__main__":
    rows = [r for r in listen.sources(ROOT) if r["style"] == "RE"]
    assert len(rows) == 28
    data = [d for row in rows for d in measures(row)]
    OUT.mkdir(parents=True, exist_ok=True)
    save("curve.csv", data)
    measurements = list(metrics(data))
    assert len(measurements) == 112
    save("metrics.csv", measurements)
    save("summary.csv", list(summarize(measurements)))
