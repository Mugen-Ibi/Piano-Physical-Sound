"""R45b development-only paired diagnostics. No recording writes or playback."""
import json
from hashlib import sha256
from pathlib import Path
import re
import sys

import numpy as np
import scipy

from research.framework.provenance import ROOT, digest
from research.framework.render import Batch
from research.experiments.harmonics import lines
from .. import observations as obs
from ..weak import models
from ..weak_detail.measure import waveform
from ..mechanism45 import analyze as mech
from ..mechanism45.detail import NAMES

HERE = Path(__file__).resolve().parent
RD = ROOT / "artifacts/rd07"
A = RD / "mechanism45/checked"
C = RD / "weak-detail44/full1/rows.jsonl"
BASE = RD / "spectra45"
EXPECT = "11c3329968a909d0888ea58e120739b999d2d4aa93ffe5c7bc781eb2a5d9cefa"
R = 48000
BANDS = {"H": (2000, 16000), "H2": (2000, 4000), "H4": (4000, 8000), "H8": (8000, 16000)}
WINDOWS = {"start": (0, 20), "first": (20, 80), "second": (80, 140), "third": (140, 200), "body": (20, 200)}
require = mech.require


def output_folder(name):
    require(re.fullmatch("[a-z][a-z0-9_-]*", name), "run label")
    return BASE / name


def write(path, obj):
    b = (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()
    if path.exists():
        require(path.read_bytes() == b, f"Different {path.name}")
    else:
        with path.open("xb") as f:
            f.write(b)


def inputs():
    require(__debug__ and digest(C) == EXPECT, "R44c input")
    library, _ = models.inspect(RD / "weak44/full1/engines", "control")
    raw = A / "detail/detail.bin"
    mf = json.loads((A / "detail/manifest.json").read_bytes())
    require(mf["detail"] == digest(raw) and mf["control"] == digest(A / "control/manifest.json"), "R45a identity")
    data = mech.read(A / "control")
    require(raw.stat().st_size == 176*7*mech.FRAMES*8, "detail length")
    stems = np.memmap(raw, mode="r", dtype="<f4", shape=(88, 2, 7, mech.FRAMES, 2))
    meta = {p.relative_to(ROOT).as_posix(): digest(p) for p in (
        C, library, A / "control/trace.bin", raw, A / "detail.json", HERE / "plan.md", HERE / "supplement.md",
        HERE / "measure.py", Path(mech.__file__), Path(obs.__file__), Path(obs.common.__file__), Path(lines.__file__),
        Path(obs.fs.__file__), Path(sys.modules[waveform.__module__].__file__))}
    items = {item["id"]: (item, path, cue, events) for item, path, cue, events in obs.items()}
    rows = [json.loads(b) for b in C.read_bytes().splitlines()]
    require(len(items) == len(rows) == 970 and set(items) == {r["id"] for r in rows}, "cohort")
    groups = {}
    for r in rows:
        item, path, cue, events = items[r["id"]]
        require(all(r[k] == v for k, v in item.items() if k != "expected") and cue == r["t"]
                and r["sha"] == item.get("expected", r["sha"]), "metadata")
        if r.get("dyn", r["v"]) not in (12, 111, "P", "F"):
            continue
        require(r["sha"] == digest(path), "recording hash")
        groups.setdefault((r["set"], r["key"]), []).append((r, path, events))
    require(len(groups) == 118 and all(len(p) == 2 for p in groups.values()), "endpoint count")
    return data, stems, Batch(library, backend="avx2"), groups, meta


def frame(x, rate, i, a, b):
    start, end = i + round(rate*a/1000), i + round(rate*b/1000)
    require(0 <= start < end <= len(x), "missing frame")
    return x[start:end]


def level(p):
    return float(10*np.log10(p)) if p > 0 else None


def levels(x, rate, i):
    a, b = [level(mech.power(frame(x, rate, i, *w))) for w in [(0, 20), (20, 200)]]
    return dict(attack=a, body=b, relative=a-b)


def spectrum(x, rate):
    return lines.power(lines.spectrum(x, rate))


def noise_probe(y, rate, i, maps, duration=None):
    if duration:
        starts = [i - round((duration+5)*rate/1000)]
    elif maps:
        starts = [round(rate*j/1000) for j in range(110, 320-19, 20)]
        require(starts[-1] + round(rate*.02) <= i, "background overlaps")
    else:
        starts = [i - round(rate*j/1000) for j in (80, 60, 40)]
    if min(starts) < 0:
        return None
    def power(j):
        z = frame(y, rate, j, 0, duration or 20)
        return [mech.power(z), spectrum(z, rate)[2000:16000].sum()]
    floor = np.max([power(j) for j in starts], axis=0)
    return [level(a/b) if b > 0 else None for a, b in zip(power(i), floor, strict=True)]


def template(y, rate, t, old, anchor):
    # Full-length R44c control or recording. Require the actual stored levels and counts.
    _, p, _ = lines.prepare(y, rate, t)
    ref = p[0, 20:16000].sum()
    if anchor is None:
        anchor = lines.persistent(p)
        anchor = anchor[(anchor >= 2006) & (anchor < 15994)]
    f = anchor[lines.detection(p[0], anchor) & lines.detection(p[1], anchor)]
    excess = lines.components(p[0], f, ref)[0].sum()
    require(len(f) == old["counts"][1], "R44c line count")
    np.testing.assert_allclose([excess, p[0, 2000:16000].sum()/ref],
                               [old["persistent"], old["total"][0]], rtol=1e-10, atol=1e-16)
    bins = (f[:, None] + np.arange(-5, 6)).ravel()
    require(np.unique(bins).size == bins.size, "duplicate center bins")
    return anchor, f, bins, level(excess)


def spectral(y, rate, i, bins):
    p = spectrum(frame(y, rate, i, 20, 200), rate)
    ref = p[20:16000].sum()
    inside = p[bins].sum()
    total = p[2000:16000].sum()
    require(ref > 0 and 0 <= inside <= total, "line closure")
    out = dict(ref=level(ref), line=level(inside/ref), outside=level((total-inside)/ref))
    for name, w in WINDOWS.items():
        z = p if name == "body" else spectrum(frame(y, rate, i, *w), rate)
        sums = {k: z[a:b].sum() for k, (a, b) in BANDS.items()}
        require(abs(sums["H"] - sum(sums[k] for k in ("H2", "H4", "H8"))) < 1e-12*sums["H"], "band closure")
        out.update({k+"_"+name: level(v/ref) for k, v in sums.items()})
    return out


def variants(record, components, x, prior):
    t = record["trace"].astype(float)
    require(np.array_equal(x[:mech.FRAMES], record["out"]), "R45a PCM differs")
    mech.measure(record)
    full, wire = t[:, :2], t[:, 2:4]
    near = components[4:].sum(axis=0)
    delta = full - wire - components.sum(axis=0)
    err = (mech.power(delta)/mech.power(full))**.5
    require(err < 1e-5, "waveform reconstruction")
    v = {"control": full, "wire": wire, "no_wire": full-wire, "no_near": full-near}
    for k, stem in zip(NAMES, components, strict=True):
        v["no_"+k] = full-stem
        def score(a):
            return np.array(list(levels(.70*a, R, 0).values()))
        np.testing.assert_allclose(score(full) - score(full-stem), prior[k], rtol=0, atol=1e-10)
    require(max(abs(.70*a).max() for a in v.values()) < .68, "limiter")
    return {name: .70*a for name, a in v.items()}, err


def analyze_pair(pair, data, stems, bank, previous):
    anchors = {"real": None, "control": None}
    out = []
    for j, (r, path, events) in enumerate(sorted(pair, key=lambda p: p[0]["v"], reverse=True)):
        k, b1, cue = r["key"], r["set"] == "b1", r["t"]
        require(r.get("dyn", r["v"]) == ((111, 12) if b1 else ("F", "P"))[j], "order")
        rate, raw = obs.fs.read(path, seconds=3)
        control = waveform(bank, events, {"hash": r["pcm"]["control"]}, cue)
        row = {key: r[key] for key in ("id", "v", "ped", "key", "set", "t", "sha", "dyn") if key in r}
        row.update(pcm=r["pcm"]["control"], rate=rate, values={}, timing={})
        for family, x, sr in (("real", raw, rate), ("control", control, R)):
            old = r[family]
            t = old["time"]["fixed"]
            i = round(t*sr)
            y = obs.common.highpass(sr, x)
            full_levels = levels(y, sr, i)
            np.testing.assert_allclose(list(full_levels.values())[:2], old["level"]["fixed"][:2], rtol=0, atol=1e-9)
            anchor, f, bins, excess = template(y, sr, t, old["band"], anchors[family])
            anchors[family] = anchor
            timing = row["timing"][family] = dict(fixed=t, hz=f.tolist(), persistent=excess, full=full_levels)
            if k >= 76:
                tone = old["tone"]["onsets"][0]
                timing["tone_ms"] = None if tone is None else 1000*(tone-t)
                timing["tone"] = None if tone is None else levels(y, sr, round(tone*sr))
            if not b1:
                timing["midi"] = levels(y, sr, round(cue*sr))
            if family == "real":
                row["background"] = noise_probe(y, sr, i, not b1)
                if b1:
                    for d in (20, 5):
                        row[f"prior{d}"] = noise_probe(x, sr, i, False, d)
            signals = {family: x}
            if b1 and family == "control":
                prior = {n: v["weak" if j else "strong"] for n, v in previous[str(k)].items()}
                other, row["reconstruction"] = variants(data[k-21, 1-j], stems[k-21, 1-j].astype(float), x, prior)
                signals.update(other)
            for name, z in signals.items():
                stop = i + round(.22*sr)
                require(stop <= len(z), "short record")
                h = obs.common.highpass(sr, z[:stop])
                entry = row["values"][name] = levels(h, sr, i)
                entry["raw"] = levels(z, sr, i)
                if j:
                    entry.update(spectral(h, sr, i, bins))
        out.append(row)
    return out


def run(folder):
    data, stems, bank, groups, meta = inputs()
    previous = json.loads((A / "detail.json").read_bytes())["keys"]
    rows = []
    for idx, pair in enumerate(groups.values(), 1):
        rows.extend(analyze_pair(pair, data, stems, bank, previous))
        if idx % 20 == 0:
            print(idx, flush=True)
    require(len(rows) == 236 and all(digest(ROOT / p) == h for p, h in meta.items()), "incomplete or changed inputs")
    folder.mkdir(exist_ok=True, parents=True)
    write(folder / "rows.json", rows)
    write(folder / "inputs.json", dict(inputs=meta, rows=digest(folder/"rows.json"),
          numpy=np.__version__, scipy=scipy.__version__, python=sys.version))
    print(digest(folder/"rows.json"))


if __name__ == "__main__":
    run(output_folder(sys.argv[1]))
