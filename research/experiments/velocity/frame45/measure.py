"""R45c: fixed resonances. Original development recordings, frozen control and R45a frame only."""
import json
from pathlib import Path
import re
import sys

import numpy as np
import scipy
from scipy.signal import find_peaks

from ..spectra45.measure import (
    A, C, EXPECT, R, RD, ROOT, Batch, digest, frame, lines, mech, models, obs, require, waveform, write,
)

HERE = Path(__file__).resolve().parent
TARGET = np.array([2111, 2457, 3041])
BINS = TARGET[:, None] + np.arange(-5, 6)


def folder(name):
    require(re.fullmatch("[a-z][a-z0-9_-]*", name), "run label")
    return RD / "frame45" / name


def db(p):
    return 10 * np.log10(p)


def tune(y, rate, i, k):
    """Robust comb fit to strong strike below 1950 Hz, or single high fundamental."""
    f0 = 440 * 2 ** ((k-69)/12)
    p = lines.power(lines.spectrum(frame(y, rate, i, 20, 600), rate))
    pk = find_peaks(p, distance=8, prominence=p.max()*1e-6)[0]
    a, b, c = np.log(p[pk-1]), np.log(p[pk]), np.log(p[pk+1])
    hz = pk + .5 * (c-a) / (2*b-a-c)
    near = np.flatnonzero(abs(hz/f0-1) <= .055)
    first = hz[near[p[pk[near]].argmax()]] if len(near) else None
    hz = hz[(hz >= 22) & (hz < 1950)]
    if f0 > 970 or len(hz) < 2:
        return dict(f1=first or f0, B=0., matched=int(first is not None), method="single" if first else "nominal")
    # Coarse-to-fine fit with bounded residual influence. No 2-4 kHz peaks in the fit.
    n = np.arange(1, min(60, int(1950/(.945*f0)))+1)
    nearest = np.abs(np.arange(0, 1951, .1)[:, None] - hz).min(1)
    def best(t, stretch, width):
        pred = t[:, None, None] * n * np.sqrt((1+stretch[:, None]*n*n)/(1+stretch[:, None]))
        d = nearest[np.minimum(np.rint(pred*10).astype(int), len(nearest)-1)]
        d[pred >= 1950] = 100
        score = np.maximum(0, 1-(d/width)**2).sum(-1)
        if first is not None:
            score += np.maximum(0, 1-abs(t[:, None]-first)/width)
        j, l = np.unravel_index(score.argmax(), score.shape)
        return t[j], stretch[l], int((d[j, l] <= 2).sum())
    u = f0*np.linspace(.945, 1.055, 121)
    if first is not None:
        u = np.unique(np.r_[u, first])
    f, B, count = best(u, np.r_[0, np.geomspace(1e-6, .04, 121)], 4.)
    f, B, count = best(np.linspace(f-f0*.002, f+f0*.002, 41),
                       np.linspace(max(0., B*.8-1e-6), B*1.2+1e-6, 41), 2.)
    if count < 2:
        return dict(f1=first or f0, B=0., matched=int(first is not None), method="single" if first else "nominal")
    return dict(f1=f, B=B, matched=count, method="fit")


def detect(c, compare=None):
    p = lines.power(c)
    f = lines.persistent(p)
    f = f[(f >= 2000) & (f < 4000)]
    def phases(j):
        dot = np.sum(c[j+1, f] * c[j, f].conj(), axis=1)
        return np.angle(dot * np.exp(-2j*np.pi*.2*f), deg=True)
    phase, later = phases(0), phases(1)
    tri = (abs(later) <= 60) & lines.detection(p[2], f)
    bins = f[:, None] + np.arange(-5, 6)
    power = p[:, bins].sum(2)
    refs = p[0, 20:16000].sum()
    total = p[:, 2000:4000].sum(1)
    probes = p[:, BINS].sum(2)
    compare_power = None if compare is None else compare[bins].sum(1)
    peaks = []
    for j, hz in enumerate(f):
        ratio = None if compare is None or compare_power[j] == 0 else db(power[0, j]/compare_power[j])
        peaks.append(dict(hz=int(hz), phase=phase[j], tri=bool(tri[j] and abs(phase[j]) <= 60),
                          ref=db(power[0, j]/refs), band=db(power[0, j]/total[0]),
                          drop=db(power[1, j]/power[0, j]), contrast=ratio))
    return dict(lines=peaks, ref=db(refs), band=db(total/refs).tolist(),
                target=db(probes/refs).tolist(), target_sum=db(probes.sum(1)/refs).tolist(),
                background=None if compare is None else db(compare[2000:4000].sum()/refs))


def modal(t):
    phase = (2*np.pi*t[:, None])*TARGET
    return np.column_stack([np.cos(phase), np.sin(phase)]) * np.exp(
        -t[:, None]*np.tile(2.7+.00035*TARGET, 2))


def decompose(control, i, stem):
    full = frame(control, R, i, 20, 200)
    part = frame(stem, R, i, 20, 200)
    basis = modal(np.arange(len(full))/R)
    w = np.hanning(len(full))[:, None]
    weights = np.linalg.lstsq(w*basis, w*part, rcond=None)[0]
    result = {}
    for name, x in (("full", full), ("frame", part), ("muted", full-part), ("fit", basis@weights)):
        p = lines.power(lines.spectrum(x, R))
        if name == "full":
            ref = p[20:16000].sum()
        result[name] = dict(probe=db(p[BINS].sum(1)/ref).tolist(),
                            sum=db(p[BINS].sum()/ref), band=db(p[2000:4000].sum()/ref))
    return result, weights, ref


def inject(c, weights, ref, sr):
    # First-window power matched via normalization to the corresponding control body.
    scale = np.sqrt(lines.power(c[0])[20:16000].sum()/ref)
    m = modal(np.arange(round(.58*sr))/sr) @ weights * scale
    z = np.array([lines.spectrum(frame(m, sr, 0, j, j+180), sr) for j in (0, 200, 400)])
    results = {}
    for gain in (0, 10, 20):
        test = detect(c+10**(gain/20)*z)
        results[str(gain)] = [p["hz"] for p in test["lines"] if abs(p["phase"]) <= 60]
    return results


def run(dest):
    require(__debug__ and digest(C) == EXPECT, "R44c rows")
    data = mech.read(A/"control")
    raw = A/"detail/detail.bin"
    manifest = json.loads((A/"detail/manifest.json").read_bytes())
    require(digest(raw) == manifest["detail"] and digest(A/"control/manifest.json") == manifest["control"],
            "R45a details")
    parts = np.memmap(raw, mode="r", dtype="<f4", shape=(88, 2, 7, mech.FRAMES, 2))
    library = models.inspect(RD/"weak44/full1/engines", "control")[0]
    bank = Batch(library, backend="avx2")
    files = (C, A/"control/trace.bin", raw, library, HERE/"plan.md", Path(__file__), Path(obs.__file__),
             Path(obs.fs.__file__), Path(obs.common.__file__), Path(lines.__file__), Path(mech.__file__),
             Path(sys.modules[waveform.__module__].__file__), HERE.parent/"spectra45/measure.py")
    meta = {p.relative_to(ROOT).as_posix(): digest(p) for p in files}
    records = {r["id"]: r for r in map(json.loads, C.read_bytes().splitlines())}
    items = list(obs.items())
    require(len(items) == len(records) == 970, "cohort size")
    rows = []
    for idx, (item, path, cue, events) in enumerate(items):
        r = records.pop(item["id"])
        require(all(r[k] == v for k, v in item.items() if k != "expected") and cue == r["t"]
                and r["sha"] == digest(path) == item.get("expected", r["sha"]), "recording identity")
        key, v, source = r["key"], r["v"], r["set"]
        rate, signal = obs.fs.read(path, seconds=3)
        control = source == "b1" and v in (12, 111)
        for family in (("real", "control") if control else ("real",)):
            if family == "control":
                rate = R
                signal = waveform(bank, events, {"hash": r["pcm"]["control"]}, cue)
            y = obs.common.highpass(rate, signal)
            t = r[family]["time"]["fixed"]
            i = round(rate*t)
            c, p, _ = lines.prepare(y, rate, t)
            np.testing.assert_allclose(p[0, 2000:16000].sum()/p[0, 20:16000].sum(),
                                       r[family]["band"]["total"][0], atol=1e-16, rtol=1e-10)
            bg = None
            if family == "real":
                bgstart = i + round(2.1*rate) if source == "b1" else round(.11*rate)
                require(source == "b1" or bgstart+round(.18*rate) <= i, "MAPS comparison")
                bg = lines.power(lines.spectrum(frame(y, rate, bgstart, 0, 180), rate))
                original = c, rate
            row = dict(id=item["id"], key=key, dyn=r.get("dyn", v), ped=r.get("ped"), rate=rate,
                       source=source if family == "real" else family, t=t,
                       sha=r["sha"] if family == "real" else r["pcm"]["control"], **detect(c, bg))
            if row["dyn"] in (111, "F"):
                row["tuning"] = tune(y, rate, i, key)
            if family == "control":
                j = int(v == 111)
                rawrow = data[key-21, j]
                require(np.array_equal(signal[:mech.FRAMES], rawrow["out"]), "R45a control")
                stems = parts[key-21, j].astype(float)
                trace = rawrow["trace"].astype(float)
                relative = np.linalg.norm(trace[:, :2]-trace[:, 2:4]-stems.sum(0))/np.linalg.norm(trace[:, :2])
                require(relative < 1e-5, "R45a decomposition")
                row["path"], coeff, ref = decompose(signal, i, .7*stems[2])
                row.update(speed=float(rawrow["speed"]), relative=relative)
                if key <= 44:
                    row["injected"] = inject(original[0], coeff, ref, original[1])
            rows.append(row)
        if idx % 150 == 0:
            print(idx, flush=True)
    require(not records and len(rows) == 1146 and all(digest(ROOT/p) == h for p, h in meta.items()), "inputs")
    dest.mkdir(parents=True, exist_ok=True)
    write(dest/"rows.json", rows)
    write(dest/"inputs.json", dict(inputs=meta, numpy=np.__version__, scipy=scipy.__version__, python=sys.version,
                                  rows=digest(dest/"rows.json")))
    print(digest(dest/"rows.json"))


if __name__ == "__main__":
    run(folder(sys.argv[1]))
