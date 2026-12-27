"""Independent R45c checks: scipy FFT, scalar bins and phases, separate recurrence counting."""
from collections import Counter
import json
from math import log10, sqrt
from statistics import median
import sys

import numpy as np
from scipy.fft import rfft
from scipy.io.wavfile import read
from scipy.signal import butter, sosfiltfilt, windows

from .measure import A, ROOT, digest, folder, mech, obs, require, write

PROBES = (2111, 2457, 3041)


def db(p):
    return 10*log10(p)


def transform(stereo, fs):
    w = windows.hann(stereo.shape[1])
    c = rfft(stereo*w, n=fs, axis=-1, workers=1) / sqrt(fs*np.dot(w, w))
    return c, (c.real**2+c.imag**2).sum(0)


def near(p, f, d=5):
    return sum(p[f-d:f+d+1])


def spectra(r, path):
    fs, raw = read(path)
    x = raw[:3*fs].T.astype(float)
    if raw.dtype.kind == "i":
        x /= 2**(8*raw.dtype.itemsize-1)
    i = round(r["t"]*fs)
    sos = butter(3, 40/fs, btype="high", output="sos")
    y = np.array([sosfiltfilt(sos, channel) for channel in x])
    start = i+round(2.1*fs) if r["source"] == "b1" else round(.11*fs)
    _, bg = transform(y[:, start:start+round(.18*fs)], fs)
    delta, prev, phases = [], None, []
    for j in range(3):
        lo = i+round((.02+.2*j)*fs)
        c, p = transform(y[:, lo:lo+round(.18*fs)], fs)
        if j == 0:
            ref = sum(p[20:16000])
            delta.extend((db(ref)-r["ref"], db(sum(bg[2000:4000])/ref)-r["background"]))
        delta += [db(near(p, f)/ref)-a for f, a in zip(PROBES, r["target"][j], strict=True)]
        delta.append(db(sum(p[2000:4000])/ref)-r["band"][j])
        for line in r["lines"]:
            f = line["hz"]
            if j == 0:
                delta.extend((db(near(p, f)/ref)-line["ref"], db(near(p, f)/near(bg, f))-line["contrast"]))
                require(p[f-1] < p[f] > p[f+1], "not a local maximum")
            if j < 2:
                require(near(p, f)/11 > 10**.6*sum(p[f-z]+p[f+z] for z in range(11, 17))/12, "density")
            if j == 1:
                z = np.vdot(prev[:, f], c[:, f])
                angle = np.angle(z, deg=True) - 72*(f % 5)
                phases.append(abs((angle-line["phase"]+180) % 360 - 180))
        prev = c
    return max(map(abs, delta)), max(phases, default=0.), x, fs, i


def steady(x, fs, i, center):
    def peak(start):
        _, p = transform(x[:, start:start+fs], fs)
        k = max(range(center-3, center+4), key=p.__getitem__)
        if p[k] <= max(p[k-1], p[k+1]):
            return None
        peak = near(p, k, 1)
        if peak <= 10**.6 * sum(p[k-j]+p[k+j] for j in range(5, 11))/4:
            return None
        a, b, c = map(log10, p[k-1:k+2])
        return k+.5*(a-c)/(a+c-2*b), db(peak)
    a, b = [peak(i+round(t*fs)) for t in (.02, 1.22)]
    return a is not None and b is not None and abs(a[0]-b[0]) <= .5 and abs(a[1]-b[1]) <= 3


def recurrence(rows, stats, mode, count):
    by_key = Counter()
    tuning = {r["key"]: r["tuning"] for r in rows if "tuning" in r}
    for r in rows:
        k = r["key"]
        t = tuning[k]
        for a in r["lines"]:
            if abs(a["phase"]) > 60:
                continue
            if mode in ("strict", "fit12"):
                f1, B = t["f1"], t["B"]
                if any(abs(n*f1*sqrt((1+n*n*B)/(1+B))-a["hz"]) <= 12
                       for n in range(1, int(4100/f1)+2)):
                    continue
            if mode == "strict" and (not a["tri"] or a["contrast"] is None or a["contrast"] < 10):
                continue
            if mode == "no_candidates" and any(abs(f-a["hz"]) <= 12 for f in (2882, 3362)):
                continue
            for f in range(max(2000, a["hz"]-3), min(4000, a["hz"]+4)):
                by_key[k, f] += 1
    for name, n in (("one", 1), ("repeat", count)):
        scores = Counter(f for (k, f), hits in by_key.items() if hits >= n)
        expected = stats[name]
        require(max(scores.values(), default=0) == expected["maximum"], "recurrence maximum")
        for v in expected["top"] + expected["fixed"]:
            require(v["n"] == scores[v["hz"]], "recurrence votes")


def control(rows, summary):
    data = mech.read(A/"control")
    frame = np.memmap(A/"detail/detail.bin", mode="r", dtype="<f4", shape=(176, 7, 11520, 2))
    delta = []
    match = {v: [] for v in (12, 111)}
    for r in rows:
        if r["key"] > 44:
            continue
        start = round(48000*r["t"]) + 960
        k = (r["key"]-21)*2 + int(r["dyn"] == 111)
        x = data.reshape(176)["out"][k].astype(float)
        z = frame[k, 2].astype(float)*.7
        values = {}
        for name, signal in (("full", x), ("frame", z), ("muted", x-z)):
            _, p = transform(signal[start:start+8640].T, 48000)
            if name == "full":
                ref = sum(p[20:16000])
            values[name] = db(sum(near(p, f) for f in PROBES)/ref)
            delta.extend((values[name]-r["path"][name]["sum"], db(sum(p[2000:4000])/ref)-r["path"][name]["band"]))
        match[r["dyn"]].append(values["muted"]-values["full"])
    for k, v in match.items():
        require(len(v) == 24, "control count")
        delta.append(median(v)-summary["groups"]["low"]["strikes"][str(k)]["path"]["delta_sum"])
    return max(map(abs, delta))


def run(dest):
    files = {n: dest/f"{n}.json" for n in ("rows", "inputs", "summary", "explore")}
    rows, meta, stats, follow = [json.loads(p.read_bytes()) for p in files.values()]
    require(all(digest(ROOT/k) == v for k, v in meta["inputs"].items()), "input drift")
    require(digest(files["rows"]) == meta["rows"] == stats["rows"] == follow["rows"], "rows changed")
    paths = {item["id"]: path for item, path, _, _ in obs.items()}
    max_db, phase, count, matches = 0., 0., 0, Counter()
    for s in ("b1", "maps", "control"):
        group = [r for r in rows if r["source"] == s]
        repeat = 5 if s == "b1" else 2
        for mode in ("phase", "fit12"):
            recurrence(group, stats[s]["scan"][mode], mode, repeat)
        if s == "control":
            max_db = max(max_db, control(group, stats[s]))
            continue
        recurrence(group, stats[s]["scan"]["strict"], "strict", repeat)
        recurrence(group, follow[s]["no_candidates"], "no_candidates", repeat)
        for r in group:
            if s == "b1" and r["dyn"] != 12 and not (r["key"] <= 44 and r["dyn"] == 111):
                continue
            path = paths[r["id"]]
            require(r["sha"] == digest(path), "reference drift")
            error, degrees, x, fs, i = spectra(r, path)
            max_db, phase = max(error, max_db), max(degrees, phase)
            count += 1
            if s == "b1" and r["dyn"] == 12:
                for f in (2882, 3362):
                    matches[f] += int(steady(x, fs, i, f))
    require(count == 202 and max_db < 1e-7 and phase < 1e-6, (count, max_db, phase))
    for k, n in matches.items():
        require(n == follow["long"]["12"][str(k)]["stable"], "long persistence")
    out = dict(spectra=count, control=48, steady=dict(matches), max_db=max_db, max_phase_deg=phase,
               files={k: digest(p) for k, p in files.items()}, script=digest(__file__))
    write(dest/"verify.json", out)
    print(out)


if __name__ == "__main__":
    run(folder(sys.argv[1]))
