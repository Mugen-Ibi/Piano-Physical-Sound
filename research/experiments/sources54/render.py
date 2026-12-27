"""R54b. Test additive reconstruction and store synchronized development transients."""

import argparse
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.experiments.window53 import panel as g

from .model import BLOCKS, SUITE

p, h, require = g.p, g.h, g.require
RATE = h.pcm.RATE
FIRST = -4800
END = 24000
NAMES = ("real", "legacy", *SUITE.names)


def stored(row, wav):
    fs, x = h.m.fs.read(wav, seconds=9)
    t, off = row["offsets_ms"]
    return fs, x, t * 0.001, off * 0.001


def isolate(batch, n, events):
    e = batch.instance()
    e.reset()
    x = h.render.schedule(e, n, [v for v in events if v.frame < n])
    require(np.isfinite(x).all(), "Nonfinite waveform")
    return x.astype(float)


def window(y, fs, t):
    # Leave at least 0.5 s beyond the window before filtering any synthetic path.
    x = h.c.highpass(fs, y)
    start = round(t * fs)
    d = math.gcd(fs, RATE)
    section = x[start + round(FIRST * fs / RATE) : start + round(END * fs / RATE)]
    z = g.resample_poly(section, RATE // d, fs // d, axis=0)
    require(z.shape == (END - FIRST, 2) and np.isfinite(z).all(), "Slice")
    return z


def observe(out, batches, row):
    perf, wav, gesture = h.performance(row)
    fs, x, a, b = stored(row, wav)
    t = perf.notes[0][0]
    mark, legacy = batches["control"].performance(*gesture)
    require(mark == row["synth"], "Control replay mismatch")
    n = round((t + b + 1.1) * RATE)
    s = {name: isolate(v, n, gesture[1]) for name, v in batches.items()}
    raw = s["raw"]
    difference = sum(s[name] for name in BLOCKS) - raw
    peak = float(abs(difference).max())
    rel = float(np.sqrt(np.mean(difference**2) / np.mean(raw**2)))
    require(peak < 3e-5 and rel < 3e-4, f"Reconstruction error {g.key(row)} {peak} {rel}")
    saturated = int((s["control"] != raw).sum())
    require(np.array_equal(h.pcm.legacy(s["control"].astype("<f4"))[1], legacy[:n]), "Short stream changed")
    bank = [window(x, fs, t + a), window(legacy, RATE, t + b)]
    bank.extend(window(y, RATE, t + b) for y in s.values())
    path = out / (row["id"] + ".npy")
    matrix = np.asarray(bank, dtype="<f8")
    if not path.exists():
        with path.open("xb") as f:
            np.save(f, matrix, allow_pickle=False)
    require(np.array_equal(matrix, np.load(path, allow_pickle=False)), "Transient changed")
    return {
        "id": row["id"],
        "sha256": p.digest(path),
        "peakError": peak,
        "relativeError": rel,
        "limited": saturated,
        "rawPeak": float(abs(raw).max()),
    }


def run(root, out):
    t = time.monotonic()
    files, tags = SUITE.instruments(root / "engines")
    batches = {name: h.render.Batch(f, backend="avx2") for name, f in files.items()}
    rows = [r for r in h.panels()["r32"]["rows"] if r["style"] == "NO"]
    require(len(rows) == 90 and tuple(batches) == SUITE.names, "Fixed cohort")
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        marks = list(pool.map(lambda r: observe(out, batches, r), rows))
    require(SUITE.instruments(root / "engines")[1] == tags, "Changed binaries")
    artifact = out / "sources.json"
    scripts = (__file__, h.__file__, h.render.__file__, h.pcm.__file__, h.c.__file__, g.__file__)
    result = {
        "study": "R54b",
        "models": tags,
        "order": list(NAMES),
        "inputs": rows,
        "observations": marks,
        "scripts": {Path(s).resolve().relative_to(p.ROOT).as_posix(): p.digest(s) for s in scripts},
        "host": p.environment(),
        "settings": batches["control"].descriptor,
    }
    if not artifact.exists():
        p.write_new(artifact, result)
    require(h.read(artifact) == result, "Input or source change")
    print(p.digest(artifact), round(time.monotonic() - t, 2))
    print({k: max(m[k] for m in marks) for k in ("peakError", "relativeError", "limited", "rawPeak")})


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("root", type=Path)
    q.add_argument("out", type=Path)
    a = q.parse_args()
    run(a.root, a.out)
