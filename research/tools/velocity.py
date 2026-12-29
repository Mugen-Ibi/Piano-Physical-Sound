"""Compare a local build with the project's archived acoustic measurements.

Usage: python research/tools/velocity.py build/Release/atelier.exe
No network, sample libraries, or reference recordings required.
"""
import argparse
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from acoustics import compare, measure, read_results

ROOT = Path(__file__).resolve().parents[2]


def sources():
    for suffix in ["", "-validation", "-test", "-reserve", "-treble"]:
        yield "Iowa", read_results("iowa" + suffix)
    yield "C5", read_results("c5-reference")


def key(row):
    return int(row["midi"]), int(row["velocity"])


def compare_dynamics(ref, synth):
    errors = compare(ref, synth)
    pairs = {}
    for r, m in zip(ref, synth, strict=True):
        if r["midi"] >= 105 or r["cents"] is None or abs(r["cents"]) > 55:
            continue
        pairs.setdefault(int(r["midi"]), {})[r["dynamic"]] = m["body_dbfs"] - r["body_dbfs"]
    for a, b in [("pp", "mf"), ("mf", "ff")]:
        errors[f"{b}_{a}_span_db"] = [abs(p[b] - p[a]) for p in pairs.values() if a in p and b in p]
    return {name: {"count": len(e), "mae": round(float(np.mean(e)), 4)} for name, e in errors.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe", type=Path)
    parser.add_argument("--dynamics", type=int, default=100, help="touch width in percent (60..140)")
    args = parser.parse_args()
    if not 60 <= args.dynamics <= 140:
        parser.error("dynamics must be in 60..140")
    # Omit the default option to also allow measurements of older builds.
    options = [] if args.dynamics == 100 else ["--dynamics", str(args.dynamics)]
    exe = args.exe.resolve(strict=True)
    refs = {}
    for instrument, data in sources():
        refs.setdefault(instrument, []).extend(data)
    inputs = sorted({key(row) for table in refs.values() for row in table})
    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        def render(pair):
            k, v = pair
            dest = Path(tmp) / f"{k}-{v}.wav"
            subprocess.run([str(exe), "tone", str(k), str(v), "5", str(dest), *options], cwd=ROOT,
                           check=True, stdout=subprocess.DEVNULL)
            rate, pcm = wavfile.read(dest)
            return measure(rate, pcm.astype(float) / (2 ** (8 * pcm.itemsize - 1)), k)

        with ThreadPoolExecutor(max_workers=4) as pool:
            samples = dict(zip(inputs, pool.map(render, inputs), strict=True))
    out = {"tones": len(inputs)}
    for instrument, data in refs.items():
        measured = [{"midi": r["midi"], "velocity": r["velocity"],
                     **{f"h{i}_db": None for i in range(1, 9)}, **samples[key(r)]} for r in data]
        out[instrument] = compare_dynamics(data, measured)
    print(json.dumps(out, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
