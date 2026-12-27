"""R45g の保存済み観測を読み、別解と照合する。既存ファイルは上書きしない。"""
import gzip
import hashlib
import json
import math
import sys
import traceback
from itertools import product
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

ROOT = Path("artifacts/rd07/shock45/g1")
RATES = (44100, 48000, 88200, 96000)
POINTS = [(21, 1), (21, 5), (44, 2), (45, 1), (62, 3), (67, 2), (72, 4), (84, 1), (108, 5)]
LAWS = ("control", "none", "bare")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def spectrum(values, dt):
    # Zero-padded real FFT to seed a stationary point of squared response.
    n = 524288 if len(values) > 1000 else 32768
    freq = np.fft.rfftfreq(n, dt)
    band = np.flatnonzero((freq > 20) & (freq < 16000))
    j = band[np.argmax(freq[band] * abs(np.fft.rfft(values, n)[band]))]
    t = np.arange(len(values)) * dt * (2 * math.pi)
    weights = np.asarray(values) * dt

    def z(f):
        return weights * np.exp(1j * f * t)

    def derivative(f):
        terms = z(f)
        a = terms.sum()
        return ((a + 1j * f * (terms @ t)) * a.conjugate()).real

    top = brentq(derivative, max(20, freq[j - 2]), min(16000, freq[j + 2]))
    height = 2 * math.pi * top * abs(z(top).sum())
    check(all(height > 2 * math.pi * f * abs(z(f).sum()) for f in (20, 16000)), "edge")
    return {"hz": top, "amplitude_N": float(height)}


def mechanics(mass, p, eta, k, v):
    # First integral for unclipped damping; u is the signed physical speed.
    check(0 < eta * v < 0.82, "clamp possible")

    def g(u):
        return (eta * u - math.log1p(eta * u)) / eta**2

    exit_speed = brentq(lambda u: g(u) - g(v), -v, 0, xtol=1e-14)
    depth = (1000 * (p + 1) * mass * g(v) / k) ** (1 / (p + 1)) / 1000
    return {"rebound": -exit_speed / v, "compression_m": depth,
            "impulse_Ns": mass * (v - exit_speed), "loss_fraction": 1 - (exit_speed / v)**2}


def pulse(mass, p, eta, k, v, depth):
    dt = depth / v / 4096

    def acc(x, u):
        return -(k / mass) * max(1000 * x, 0)**p * (1 + eta * u)

    x, u, forces = 0., v, []
    for i in range(50000):
        a = acc(x, u)
        forces.append(-mass * a)
        if x < 0:
            break
        u2 = u + dt * a / 2
        b = acc(x + dt * u / 2, u2)
        u3 = u + dt * b / 2
        c = acc(x + dt * u2 / 2, u3)
        u4 = u + dt * c
        d = acc(x + dt * u3, u4)
        x += dt * (u + 2*u2 + 2*u3 + u4) / 6
        u += dt * (a + 2*b + 2*c + d) / 6
    else:
        raise RuntimeError("no separation")
    return spectrum(forces, dt) | {"duration_s": i * dt - x / u,
                                    "peak_N": max(forces), "impulse_Ns": math.fsum(forces) * dt}


def audit(out):
    summary = load(ROOT / "summary.json")
    info = load(ROOT / "analysis.json")
    predictions = ROOT / "predictions.json.gz"
    check(summary["data"] == sha(predictions) and summary["start"] == sha(ROOT / "analysis.json"), "chain")
    rows = json.loads(gzip.decompress(predictions.read_bytes()))
    table = {(r["law"], r["midi"], r["speed"]): r for r in rows}
    check(len(rows) == len(table) == summary["size"] == 1320, "size")
    check(set(table) == set(product(LAWS, range(21, 109), range(1, 6))), "grid")
    out["summary_sha256"] = sha(ROOT / "summary.json")
    maxima = out["maxima"] = {}
    points = out["points"] = []
    seen = set()
    held = False
    capped = 0

    def compare(prefix, actual, record):
        for name, value in actual.items():
            key = prefix + "_" + name
            diff = abs(value - record[name])
            if name != "hz":
                diff /= abs(record[name])
            maxima[key] = max(maxima.get(key, 0.), float(diff))

    for branch in LAWS[:2]:
        folder = ROOT / branch
        start, finish = load(folder / "start.json"), load(folder / "finish.json")
        check(info["inputs"][branch] == {"start": start, "result": finish}, "inputs")
        check(finish["start"] == sha(folder / "start.json"), "start digest")
        check(start["design"]["input"] == sha(folder / "grid.txt"), "grid digest")
        for name, digest in start["design"]["scripts"].items():
            check(sha(Path(name)) == digest, name)
        observer = finish["outputs"]["shock45"]
        check(observer["files"]["pulses.txt"] == sha(folder / "pulses.txt"), "pulse digest")
        check(observer["binary"]["sha256"] == sha(folder / "build/Release/shock45.exe"), "binary digest")
        grid = (folder / "grid.txt").read_text().splitlines()
        with (folder / "pulses.txt").open() as lines:
            for line, target in zip(lines, grid[1:], strict=True):
                cells = line.split()
                check(" ".join(cells[:4]) == target, "strike")
                midi, v, rate, bare = map(int, cells[:4])
                law = "bare" if bare else branch
                row = table[law, midi, v]
                data = np.array(cells[4:], dtype=np.float32).tolist()
                command, f, m, p, eta, h, k = data[:7]
                check(row["hammer"] == midi - 20 and row["params"] == dict(
                    command=command, fundamental=f, kg=m, power=p, s_per_m=eta, hardness=h, stiffness=k), "params")
                forces, end = data[7:-1], data[-1]
                obs = row["rates"][str(rate)]
                seen.add((law, midi, v, rate))
                check(forces[-1] == 0 and min(forces) == 0 and max(forces) <= 950 and end < 0, "pulse")
                check(sum(a > 0 for a in forces) == obs["samples"], "sample count")
                check(obs["limit"] == (max(forces) >= 950), "cap")
                compare("discrete", {"impulse_Ns": math.fsum(forces) / rate, "peak_N": max(forces),
                                     "rebound": -end / v}, obs)
                ref = row["reference"]
                check(ref["hold"] == (ref["band_edge"] or ref["df"] > .5 or ref["dr"] > .001), "hold")
                held |= ref["hold"] or obs["band_edge"]
                if rate == 44100:
                    capped += int(ref["peak_N"] >= 950)
                    exact = mechanics(m, p, eta, k, v)
                    compare("exact", exact, ref)
                if (midi, v) in POINTS:
                    compare("sample_fft", spectrum(forces, 1 / rate), obs)
                    if rate == 44100:
                        alt = pulse(m, p, eta, k, v, exact["compression_m"])
                        compare("rk4", alt, ref)
                        points.append(dict(law=law, midi=midi, speed=v, rk4=alt, exact=exact,
                                           reference={name: ref[name] for name in alt.keys() | exact.keys()}))
        check(int(grid[0]) == len(grid) - 1 == (3520 if branch == "control" else 1760), "grid length")
    check(seen == set(product(LAWS, range(21, 109), range(1, 6), RATES)), "coverage")
    check(summary["hold"] == held, "global hold")
    out.update(hold=held, capped=capped, observed=len(seen))
    for key, value in maxima.items():
        check(math.isfinite(value) and value < (.01 if key.endswith("_hz") else 1e-6), key)


if __name__ == "__main__":
    path = Path("artifacts/rd07/shockaudit45") / (sys.argv[1] + ".json")
    check(path.parent == Path("artifacts/rd07/shockaudit45"), "output")
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("x", encoding="utf-8") as stream:
        result = {"script_sha256": sha(Path(__file__)), "ok": False}
        try:
            audit(result)
            result["ok"] = True
            print(result["maxima"], result["hold"], result["capped"])
        except BaseException:
            result["failure"] = traceback.format_exc()
            raise
        finally:
            json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
