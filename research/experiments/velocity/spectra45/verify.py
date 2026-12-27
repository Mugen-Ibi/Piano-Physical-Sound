"""Independent arithmetic checks. Read only R45b rows and their development inputs."""
import json
from math import log10
from statistics import median
import sys

import numpy as np
from scipy.fft import rfft
from scipy.signal import butter, sosfiltfilt, windows

from .measure import (A, C, EXPECT, R, ROOT, digest, obs, output_folder, require, write)


def db(x):
    return 10*log10(x)


def filter_signal(x, i, rate):
    # Filter L and R separately, rather than passing an array with axis=0.
    sos = butter(3, 20 / (rate / 2), "highpass", output="sos")
    return np.array([sosfiltfilt(sos, c) for c in x[:i+round(.22*rate)].T])[:, i:]


def spec(y, rate):
    w = windows.hann(y.shape[-1])
    a = rfft(y*w, n=rate, workers=1)
    return np.real(a*a.conj()).sum(axis=0) / rate / sum(w*w)


def check_spectrum(y, rate, hz, expected):
    m = round(.02*rate)
    z = spec(y[:, m:10*m], rate)
    ref = sum(z[20:16000])
    bins = {f + d for f in hz for d in range(-5, 6)}
    mask = np.array([i in bins for i in range(2000, 16000)])
    inside = sum(z[2000:16000][mask])
    outside = sum(z[2000:16000][~mask])
    require(bool(inside) == (expected["line"] is not None), "zero detection")
    delta = [db(ref) - expected["ref"], db(outside/ref) - expected["outside"]]
    if inside:
        delta.append(db(inside/ref) - expected["line"])
    for label, start, stop in (("start", 0, 1), ("first", 1, 4), ("second", 4, 7), ("third", 7, 10),
                               ("body", 1, 10)):
        a = spec(y[:, start*m:stop*m], rate)
        for band, l, h in (("H2", 2, 4), ("H4", 4, 8), ("H8", 8, 16), ("H", 2, 16)):
            val = db(a[l*1000:h*1000].sum()/ref)
            delta.append(val-expected[f"{band}_{label}"])
    return max(map(abs, delta))


def secondary(rows, summary, explore):
    # Use an independent grouping and statistics path for the main findings.
    b1 = {(r["key"], r["v"]): r for r in rows if r["set"] == "b1"}
    checks = 0
    for group, keys in (("top", range(88, 109)), ("high", range(76, 109)),
                        ("mid", range(45, 76)), ("low", range(21, 45))):
        for variant, data in summary["b1"][group]["errors"].items():
            changes = []
            for k in keys:
                v = b1[k, 12]["values"]
                if v["real"]["line"] is None or v["control"]["line"] is None:
                    continue
                before = v["control"]["line"] - v["real"]["line"]
                after = v[variant]["line"] + (v[variant]["ref"] - v["control"]["ref"]) - v["real"]["line"]
                changes.append(abs(after)-abs(before))
            locked = data["locked_line"]
            require(locked["n"] == len(changes) and abs(median(changes)-locked["paired"]) < 1e-10, "line summary")
            checks += 1
            if group not in ("high", "top"):
                continue
            for mode in ("full", "tone"):
                effects = []
                for k in keys:
                    s, w = b1[k, 111], b1[k, 12]
                    if not all(r["timing"]["real"]["tone"] for r in (s, w)):
                        continue
                    def residual(r, name):
                        return r["values"][name]["attack"]-r["timing"]["real"][mode]["attack"]
                    def gap(name):
                        return abs(residual(s, name)-residual(w, name))
                    effects.append(gap(variant) - gap("control"))
                u = explore[group][mode][variant]
                require(u["n"] == len(effects) and abs(median(effects)-u["paired"]) < 1e-10
                        and sum(x > 1e-8 for x in effects) == u["worse"], "anchor summary")
                checks += 1
    return checks


def check(folder):
    rows, identity, summary, explore = [json.loads((folder / f"{name}.json").read_bytes())
                                       for name in ("rows", "inputs", "summary", "explore")]
    require(EXPECT == digest(C) and identity["rows"] == digest(folder / "rows.json")
            and all(digest(ROOT / name) == h for name, h in identity["inputs"].items()), "identity")
    cases = {item["id"]: p for item, p, _, _ in obs.items()}
    # Read fixed-size records as plain floats, without the structured reader.
    n = 11520
    trace = np.memmap(A/"control/trace.bin", dtype="<f4", mode="r", shape=(176, 3+n*13))
    detail = np.memmap(A/"detail/detail.bin", dtype="<f4", mode="r", shape=(176, 7, n, 2))
    peak = 0.
    spectral = []
    contrast = []
    for r in rows:
        src = cases[r["id"]]
        require(r["sha"] == digest(src), "recording digest")
        rate, x = obs.fs.read(src, seconds=3)
        sources = [("real", rate, x)]
        if r["set"] == "b1":
            j = 2*(r["key"]-21) + int(r["v"] == 111)
            require(list(trace[j, :2]) == [r["key"], r["v"]], "trace order")
            full = trace[j, 3:3+n*11].reshape(n, 11).astype(float)
            waves = {"control": full[:, :2], "wire": full[:, 2:4], "no_wire": full[:, :2]-full[:, 2:4],
                     "no_near": full[:, :2]-np.sum(detail[j, 4:], axis=0, dtype=float)}
            for a, part in zip(("rail", "noise", "frame", "bed", "short", "slow", "under"), detail[j], strict=True):
                waves["no_"+a] = full[:, :2]-part
            sources.extend((name, R, z*.7) for name, z in waves.items())
        for name, sr, sig in sources:
            align = r["timing"]["real" if name == "real" else "control"]
            i = round(sr*align["fixed"])
            y = filter_signal(sig, i, sr)
            expected = r["values"][name]
            m = round(sr*.02)
            for key, z in (("attack", y[:, :m]), ("body", y[:, m:10*m])):
                peak = max(peak, abs(db(np.linalg.norm(z)**2 / z.size)-expected[key]))
            if r.get("dyn", r["v"]) in ("P", 12) and (name == "real" or r["key"] in (21, 36, 60, 81, 92, 108)):
                spectral.append(check_spectrum(y, sr, align["hz"], expected))
            if r.get("dyn") == "P" and str(r["key"]) in explore["maps"]["rows"]:
                full = sosfiltfilt(butter(3, 40/sr, "high", output="sos"), sig[:i+11*m].T)
                power = spec(full[:, round(sr*.11):round(sr*.29)], sr)
                for band, a, b in (("H2", 2000, 4000), ("H4", 4000, 8000), ("H8", 8000, 16000)):
                    gap = expected["ref"]+expected[band+"_body"] - db(power[a:b].sum())
                    contrast.append(abs(gap-explore["maps"]["rows"][str(r["key"])][band][0]))
    require(peak < 1e-9 and len(spectral) == 184 and max(spectral) < 1e-6
            and len(contrast) == 60 and max(contrast) < 1e-7, (peak, len(spectral), max(spectral), max(contrast)))
    checks = secondary(rows, summary, explore)
    return dict(script=digest(__file__), inputs={p: digest(folder/f"{p}.json") for p in ("inputs", "summary", "explore")},
                level_max_db=peak, spectra=len(spectral), spectral_max_db=max(spectral), summaries=checks,
                background=len(contrast), contrast_max_db=max(contrast))


if __name__ == "__main__":
    folder = output_folder(sys.argv[1])
    result = check(folder)
    write(folder / "verify.json", result)
    print(result)
