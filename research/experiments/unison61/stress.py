"""R61 hidden end states: freed repetitions, half pedal, changing shift and velocity."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from research.framework import render
from research.framework.native import Engine, Event, Library


def trial(key, rate, backend, libraries):
    # Held times and gaps need not be multiples of either block or period.
    velocities = [8, 127, 36, 114, 88, 1, 106, 64, 77, 127, 127]
    onset_ms = [20, 183, 268, 373, 455, 536, 617, 717, 778, 907, 990]
    sustain = [0, 127, 127, 74, 61, 127, 127, 0, 127, 127, 55]
    shift = [0, 127, 0, 94, 126, 0, 27, 67, 104, 127, 0]
    cues = []
    times = [round(t * rate / 1000) + key % 7 for t in onset_ms]
    for i, t in enumerate(times):
        cues.extend([
            Event.cc(t - 11, 64, sustain[i]),
            Event.cc(t - 5, 67, shift[i]),
            Event.on(t, key, velocities[i]),
            Event.off(t + int(rate * .042), key),
        ])
    cues.append(Event.cc(cues[-1].frame + 8, 64, 0))

    def play(library):
        with Engine(library, rate, backend) as engine:
            pcm = render.schedule(engine, int(1.32 * rate), cues, chunk=257)
        if not (np.isfinite(pcm).all() and 0 < abs(pcm).max() < .991):
            raise ArithmeticError((key, rate, backend))
        return pcm.astype(float)

    x, y = map(play, libraries)
    if not np.array_equal(x[: times[1]], y[: times[1]]):
        raise ArithmeticError(("First strike changed", key, rate, backend))

    def level(pcm):
        z = [pcm[t + int(.005 * rate) : t + int(.05 * rate)] for t in times]
        return 10 * np.log10(np.mean(np.square(z), axis=(1, 2)))

    delta = np.abs(level(x) - level(y))
    if not np.isfinite(delta).all():
        raise ArithmeticError(("Silent window", key, rate, backend))
    return float(np.max(np.abs(y))), delta[1:]


def run(paths, workers):
    libraries = [Library(path) for path in paths]
    result = {}
    for rate, backend in [(48000, "avx2"), (44100, "sse2"), (96000, "avx2")]:
        def one(key):
            return trial(key, rate, backend, libraries)

        with ThreadPoolExecutor(workers) as pool:
            peak, differences = zip(*pool.map(one, range(21, 109)), strict=True)
        changes = np.stack(differences)
        key, blow = np.unravel_index(np.argmax(changes), changes.shape)
        result[f"{backend}-{rate}"] = {
            "peak": max(peak),
            "delta_db_p50_p95_max": np.percentile(changes, [50, 95, 100]).tolist(),
            "largest_at_key_strike": [int(key + 21), int(blow + 2)],
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("libraries", type=Path, nargs=2)
    arg.add_argument("-j", type=int, default=3)
    args = arg.parse_args()
    run(args.libraries, args.j)
