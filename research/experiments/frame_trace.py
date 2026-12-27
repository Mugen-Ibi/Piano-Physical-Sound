"""R33c. Decompose early *model* pressure into frame, keybed and remaining sound."""
import argparse
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import time

import numpy as np
from scipy.signal import butter, sosfiltfilt
from scipy.signal.windows import blackmanharris

from research.compare import check
from research.experiments import frame_trial as trial
from research.framework import provenance as ledger, variant
from research.framework.render import Event, schedule
from research.reproduce import canonical

HERE = Path(__file__).resolve()
RESEARCH = HERE.parents[1]
RATE, LEAD, FRAMES = 48000, 4800, 24000
CASES = [(k, v) for k in (43, 44, 54, 60, 69, 70, 71, 80, 83, 84) for v in (32, 76, 116)]
SHIFTS = (0, -5, -2, 2, 5)
PAIRS = ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))
COMPONENTS = ["frame", "bed", "other"]
WINDOWS = tuple(slice(LEAD+a*48, LEAD+b*48) for a, b in trial.frame.WINDOWS)
FILTER = butter(3, 20, fs=RATE, btype="highpass", output="sos")


def build(src, directory, jobs):
    before = variant.identity(src)
    directory.mkdir(parents=True)
    args = ["cmake", "-S", str(RESEARCH), "-B", "obj", "-DCMAKE_BUILD_TYPE=Release",
            "-DATELIER_MODEL_DIR="+str((src/"source/engine").resolve())]
    if os.name == "nt":
        args += ["-A", "x64"]
    exe = "obj/Release/frame_trace.exe" if os.name == "nt" else "obj/frame_trace"
    steps = [args, ["cmake", "--build", "obj", "--target", "frame_trace", "--config", "Release",
                    "-j", str(jobs)]]
    start = time.perf_counter()
    sources = {f.name: ledger.digest(f) for f in (HERE.with_suffix(".cpp"), RESEARCH/"CMakeLists.txt")}
    with (directory/"build.log").open("xb") as log:
        for step in steps:
            subprocess.run(step, cwd=directory, check=True, stdout=log, stderr=subprocess.STDOUT)
        with (directory/"trace.csv").open("xb") as out:
            subprocess.run([str((directory/exe).resolve()), "paths.raw"], cwd=directory,
                           check=True, stdout=out, stderr=log)
    check(before == variant.identity(src), "Changed inputs during native trace")
    ledger.write_new(directory/"capture.json", dict(schema=1, model=before, native=sources, commands=steps,
                     binary=ledger.build_identity(directory/exe), seconds=time.perf_counter()-start,
                     records={n: ledger.digest(directory/n) for n in ("trace.csv", "paths.raw")}))


def read(src, directory):
    record = json.loads((directory/"capture.json").read_bytes())
    check(record["schema"] == 1 and variant.identity(src) == record["model"], "Wrong component source")
    for p in (HERE.with_suffix(".cpp"), RESEARCH/"CMakeLists.txt"):
        check(ledger.digest(p) == record["native"][p.name], "Changed probe")
    for n in ("trace.csv", "paths.raw"):
        check(ledger.digest(directory/n) == record["records"][n], "Changed paths")
    with (directory/"trace.csv").open(encoding="ascii", newline="") as f:
        details = [{k: float(v) for k, v in row.items()} for row in csv.DictReader(f)]
    check([(x["key"], x["velocity"]) for x in details] == CASES, "Changed impulses")
    for row in details:
        check(all(np.isfinite(v) for v in row.values()) and row["case_error"] <= 2e-5,
              "Frame summation mismatch")
        check(row["landing"] == (1728 if row["key"] >= 71 else -1) and
              (row["rebound"] > 0) == (row["key"] >= 71), "Invalid landing")
        active = 44 <= row["key"] <= 83 and row["speed"] > .44
        check((row["bed"] > 0) == active and abs(row["kick1"]/row["kick0"]-.57) < 1.e-6,
              "Keybed excitation mismatch")
    paths = np.fromfile(directory/"paths.raw", dtype="<f4").reshape(len(CASES), FRAMES, 2, 2)
    check(np.isfinite(paths).all() and not np.any(paths[:, :LEAD]), "Invalid path trace")
    return details, paths, record


def closure(parts, mixed):
    """Resolution of a float32 summation regrouped by physical source."""
    if not (parts.shape == (3, FRAMES, 2) and mixed.shape == (FRAMES, 2) and
            np.isfinite(parts).all() and np.isfinite(mixed).all()):
        raise ValueError("Expected finite projected stereo pressure for three components")
    peak = max(float(np.max(abs(parts))), float(np.max(abs(mixed))))
    if peak >= .68:
        return dict(status="nonlinear", peak=peak)
    assembled = np.sum(parts, axis=0, dtype=np.float64)
    error = assembled - mixed
    rms = np.mean(np.square(mixed, dtype=np.float64))
    check(rms > 0, "No reference pressure")
    relative = float(np.sqrt(np.mean(error**2)/rms))
    worst = float(np.max(abs(error)))
    return dict(status="ok" if relative <= .0001 and worst <= .00002 else "residual",
                max_abs=worst, rms_ratio=relative, peak=peak)


def shift(y, ms):
    """Delay positive. Never wrap a terminal sample back into the attack."""
    if y.shape != (FRAMES, 2) or ms not in SHIFTS:
        raise ValueError("Invalid diagnostic shift")
    n = 48*ms
    if n == 0:
        return y
    x = np.zeros_like(y)
    if n < 0:
        x[:n] = y[-n:]
    else:
        x[n:] = y[:-n]
    return x


def project(parts, interval):
    """Blackman-Harris complex pressures in 40..159 Hz, matching low_modes."""
    y = parts[:, interval]
    window = blackmanharris(y.shape[1], sym=False)
    z = np.fft.rfft(y*window[None, :, None], n=RATE, axis=1)[:, 40:160]
    return z.reshape(len(parts), -1)/np.sqrt(RATE*(window@window))


def power(z):
    matrix = (z @ z.conj().T).real
    terms = [float(matrix[i, j])*(1 if i == j else 2) for i, j in PAIRS]
    combined = float(np.sum(abs(z.sum(axis=0))**2))
    check(combined > 0 and abs(sum(terms)-combined) <= 1.e-11*sum(terms[:3]), "Energy closure")
    return terms, combined


def sensitivity(parts):
    # The same fixed command origins for all variants and both pedal settings.
    filtered = sosfiltfilt(FILTER, parts, axis=1)
    components = [project(filtered, t) for t in WINDOWS]
    values, err, peaks = {}, 0., {}
    for ms in SHIFTS:
        if ms:
            moved = shift(parts[1], ms)
            peaks[str(ms)] = float(np.max(abs(parts[0]+moved+parts[2])))
            if peaks[str(ms)] >= .68:
                continue
            bed = sosfiltfilt(FILTER, moved, axis=0)[None]
        levels, inner = [], []
        for t, original in zip(WINDOWS, components, strict=True):
            z = original.copy()
            if ms:
                z[1] = project(bed, t)[0]
            terms, total = power(z)
            levels.append(total)
            inner.append(terms)
            if ms == 0:
                direct = trial.low_modes.pressure(filtered[:, t].sum(axis=0), RATE)[1][-1]
                err = max(err, float(abs(total-direct)/total))
        values[str(ms)] = dict(db=float(10*np.log10(levels[1]/levels[0])), power=levels, terms=inner)
    check(err <= 1.e-8, "Disagreement with original pressure")
    return dict(measurements=values, direct_error=err, shifted_peaks=peaks)


def sound(batch, key, velocity, pedal):
    engine = batch.instance()
    engine.reset()
    return schedule(engine, FRAMES, [Event.cc(0, 64, pedal), Event.on(LEAD, key, velocity)])


def identity(x):
    return sha256(np.ascontiguousarray(x, dtype="<f4").tobytes()).hexdigest()


def trace(variants, captures):
    start, stamp = time.monotonic(), ledger.timestamp()
    lanes, machines, recordings = {}, {}, {}
    source = trial.TREATMENTS
    for name in (*source, "rest"):
        lanes[name], machines[name] = trial.renderer(variants/name, name)
        check(machines[name]["render"] == machines["base"]["render"] and
              machines[name]["render"]["rate"] == RATE, "Different engine settings")
        if name in source:
            recordings[name] = read(variants/name, captures/name)
    rows = []
    for i, (k, v) in enumerate(CASES):
        raw = {n: recordings[n][1][i].transpose(1, 0, 2) for n in source}
        conditions = [recordings[n][0][i] for n in source]
        impulse = [{key: val for key, val in x.items() if key != "case_error"} for x in conditions]
        check(len(set(map(canonical, impulse))) == 1, "Different initial state")
        check(len({identity(raw[n][1]) for n in source if n != "flash"}) == 1, "Unrelated bed change")
        check(identity(raw["even"][0]) == identity(raw["flash"][0]), "Unrelated frame change")
        silent = impulse[0]["bed"] == 0
        for n in source:
            check(silent == (not np.any(raw[n][1])), "Invalid excitation")
        for pedal in (0, 127):
            residual = sound(lanes["rest"], k, v, pedal)
            item = dict(key=k, velocity=v, pedal=pedal, impulse=impulse[0], rest=identity(residual),
                        case_error=max(x["case_error"] for x in conditions), renders={})
            for n in source:
                complete = sound(lanes[n], k, v, pedal)
                parts = np.stack((*raw[n], residual)).astype(np.float64)
                statistics = closure(parts, complete)
                record = dict(audio=identity(complete), closure=statistics)
                if statistics["status"] == "ok":
                    record.update(sensitivity(parts))
                item["renders"][n] = record
            even, flash = [item["renders"][n]["audio"] for n in ("even", "flash")]
            check((even == flash) == silent, "Unexpected negative control")
            rows.append(item)
    for name in machines:
        check(ledger.digest(variant.verify(variants/name)) == machines[name]["binary"], "Changed variant")
    return dict(schema=1, experiment="R33c", started=stamp, elapsed=time.monotonic()-start,
                plan=ledger.digest(trial.frame.PLAN), host=ledger.environment(), rate=RATE, lead=LEAD,
                frames=FRAMES, sources={p.name: ledger.digest(p) for p in (
                    HERE, Path(trial.__file__), Path(trial.low_modes.__file__))},
                components=COMPONENTS, terms=PAIRS, windows=trial.frame.WINDOWS, engines=machines,
                probes={n: recordings[n][2] for n in source}, rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=("capture", "analyze"))
    p.add_argument("variants", type=Path)
    p.add_argument("directory", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--names", nargs="+", choices=trial.TREATMENTS, default=trial.TREATMENTS)
    p.add_argument("--jobs", type=int, default=2)
    a = p.parse_args()
    if a.task == "capture":
        for name in a.names:
            print(name, flush=True)
            build(a.variants/name, a.directory/name, a.jobs)
    else:
        if not a.out:
            p.error("analyze requires --out")
        data = trace(a.variants, a.directory)
        ledger.write_new(a.out, data)
        from collections import Counter
        print(Counter(r["closure"]["status"] for row in data["rows"] for r in row["renders"].values()))
