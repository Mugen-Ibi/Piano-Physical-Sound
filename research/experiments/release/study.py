"""R37a. Run from the repository root with a fresh output directory."""

import os, sys, json
from pathlib import Path
from hashlib import sha256

for k in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS"):
    os.environ[k] = "1"
sys.path[:0] = [".", "research/tools"]
from research.experiments.release import common
from research.experiments.release.common import m
import numpy as np
from scipy.signal import sosfiltfilt, butter

out = common.destination(sys.argv)
root = common.REFERENCE
current = common.BASELINE
old = Path("out/rd07/mapsdev06")
sources = ["real", "r32", "old"]


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-15))


def measure(p, path, floor=None):
    rate, x = m.fs.read(path, seconds=9)
    x = common.highpass(rate, x)

    def win(t, d, z=x):
        return m.slices(rate, z, t, t + d)

    start = p.notes[0][0]
    offset = common.first_offset(x, rate, start, background_end=0.32)
    t = start + offset
    ref = m.power(win(t + 0.02, 0.14))
    n = round(0.08 * rate)
    hann = np.hanning(n)
    f = np.fft.rfftfreq(n, 1 / rate)
    valid = (f >= 40) & (f <= 10000)

    def fft(a):
        j = round(rate * a)
        u = x[j : j + n]
        return np.fft.rfft(u * hann[:, None], axis=0)[valid] / np.sqrt(ref * n * (hann**2).sum())

    power = (abs(fft(t + 0.02)) ** 2).sum(1)
    order = power.argsort()[::-1]
    mask = order[: np.searchsorted(power[order].cumsum(), power.sum() * 0.9) + 1]

    def bands(a):
        y = fft(a)
        v = (abs(y) ** 2).sum(1)
        return np.array(
            [v.sum(), v[mask].sum(), max(0, v.sum() - v[mask].sum()), (abs(y[:, 0] - y[:, 1]) ** 2).sum() / 2]
        )

    bg = np.max([bands(a) for a in (0.11, 0.175, 0.24)], axis=0)
    r = {"bg": bg, "attack": bands(t + 0.02)}
    offs = [a[1] for a in p.notes[:2]]
    if p.style != "ST":
        for name, d in zip(("pre", "off0", "off80", "off160"), (-0.12, 0, 0.08, 0.16)):
            r[name] = np.mean([bands(a + offset + d) for a in offs], axis=0)
    for i in (200, 400, 800):
        r["tail" + str(i)] = bands(p.stop + offset + i / 1000)
    vals = {"offset": offset * 1000, "nBins": len(mask)}
    for name, b in r.items():
        for suffix, q in [("", b), ("_plus", b + floor if floor is not None else b)]:
            for k, v in zip(("all", "strong", "other", "side"), q):
                vals[name + "_" + k + suffix] = db(v)
            vals[name + "_width" + suffix] = db(q[3]) - db(q[0])
    if p.style != "ST" and p.notes[0][2] >= 72:
        low = sosfiltfilt(butter(3, [60, 350], fs=rate, btype="bandpass", output="sos"), x, axis=0)
        for suffix, shift in [("", offset), ("_raw", 0)]:
            curves = np.array(
                [
                    [m.power(win(a + shift + i / 1000, 0.02, low)) / ref for i in range(-120, 221, 10)]
                    for a in offs
                ]
            )
            c = curves.mean(0)
            vals["earlyPeak" + suffix] = db(c[12:27].max())
            vals["earlyTime" + suffix] = int(c[12:27].argmax()) * 10 + 10
            vals["peakTime" + suffix] = int(c.argmax()) * 10 - 110
            vals["peakGain" + suffix] = db(c.max()) - db(c[:7].mean())
            vals["peak" + suffix] = db(c.max())
            vals["peakSNR" + suffix] = db(c.max()) - db(m.power(win(0.11, 0.21, low)) / ref)
    return vals, bg


def summarize(rows):
    stats = {}
    for group, select in [
        ("NO_dry", lambda a: a["style"] == "NO" and not a["ped"] and a["key"] < 89),
        ("NO_wet", lambda a: a["style"] == "NO" and a["ped"] and a["key"] < 89),
        ("NO_high", lambda a: a["style"] == "NO" and a["key"] >= 89),
        ("RE_high", lambda a: a["style"] == "RE" and a["key"] >= 89),
        ("RE_dry", lambda a: a["style"] == "RE" and not a["ped"] and a["key"] < 89),
        ("RE_wet", lambda a: a["style"] == "RE" and a["ped"] and a["key"] < 89),
        ("ST_dry", lambda a: a["style"] == "ST" and not a["ped"] and a["key"] < 89),
        ("NO_72", lambda a: a["style"] == "NO" and 72 <= a["key"] < 89),
        ("RE_72", lambda a: a["style"] == "RE" and 72 <= a["key"] < 89),
        *[
            (
                f"NO_dry_{d}",
                lambda a, d=d: a["style"] == "NO" and not a["ped"] and a["key"] < 89 and a["dyn"] == d,
            )
            for d in "PMF"
        ],
    ]:
        cases = [a for a in rows if select(a)]
        stats[group] = {}
        for metric in sorted(set().union(*(a["real"] for a in cases))):
            if metric.endswith("_plus"):
                continue
            sample = [a for a in cases if metric in a["real"]]
            bg = "bg_" + metric.split("_")[-1]

            def array(k):
                return np.array([[a[s][k] for a in sample] for s in sources])

            v = array(metric)

            def report(z):
                if z.shape[1] == 0:
                    return [0]
                err = z[1:] - z[0]
                return [
                    z.shape[1],
                    *np.median(z, 1).round(3).tolist(),
                    *np.median(err, 1).round(3).tolist(),
                    *np.median(abs(err), 1).round(3).tolist(),
                    *(err > 0).sum(1).tolist(),
                ]

            d = stats[group][metric] = {"raw": report(v)}
            if bg in sample[0]["real"] and not metric.startswith("bg_"):
                sel = (
                    v[0] - array(bg)[0] >= 10
                    if bg != "bg_width"
                    else array(metric.replace("width", "side"))[0] - array("bg_side")[0] >= 10
                )
                d["clear"] = report(v[:, sel])
                d["added"] = report(array(metric + "_plus"))
                if metric.startswith("off"):
                    d["vsPre"] = report(v - array("pre_" + metric.split("_")[1]))
    return stats


if __name__ == "__main__":
    rows = []
    hashes = sha256()
    out.mkdir(parents=True)
    for path in common.cohort():
        match, key, midi, p = common.event(path)
        row = dict(id=p.id, style=p.style, key=key, dyn=match[2], ped=p.pressed)
        hashes.update(midi)
        floor = None
        for s, wav in zip(sources, [root / path.name, path, old / path.name]):
            hashes.update(wav.read_bytes())
            row[s], b = measure(p, wav, None if s == "real" else floor)
            if s == "real":
                floor = b
        rows.append(row)
    assert [sum(a["style"] == k for a in rows) for k in ["NO", "RE", "ST"]] == [90, 28, 90]
    stats = summarize(rows)
    print(hashes.hexdigest())
    (out / "summary.json").write_text(json.dumps(stats, ensure_ascii=False), encoding="utf8")
    (out / "rows.json").write_text(json.dumps(rows, default=float), encoding="utf8")
