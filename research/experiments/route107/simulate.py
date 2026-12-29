"""R107. Capture stereo routes from an isolated diagnostic build and the product."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

from research.framework.native import Engine, Event
from research.experiments.voicing07.collect import field, sources, ROOT


MASKS = (0, 1, 6, 7, 64, 65, 66, 68, 70, 71, 72, 80, 96, 120, 127)
RATE = 48000


def recordings():
    for split in ("dev", "b1"):
        for entry in field.entries(split):
            if 89 <= entry[1] <= 108:
                yield entry


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def run(path, output, backend):
    # One fresh process per immutable MSVC environment.
    pairs = sorted({(k, v) for _, k, v, _, _ in recordings()})
    with Engine(path, RATE, backend) as piano:
        samples = np.stack([piano.tone(k, v, .5) for k, v in pairs])
        # Four simultaneous blows stress the wide path. A retrigger breaks
        # uniformity. Odd lengths exercise both the vector and scalar tails.
        chord = []
        piano.reset()
        for i in range(48):
            changes = []
            if i == 0:
                changes = [Event.on(0, k, 103) for k in (91, 95, 99, 103)]
            if i == 7:
                changes = [Event.off(11, 95), Event.on(17, 95, 68)]
            a = np.empty((501, 2), dtype=np.float32)
            piano.process_into(a, changes)
            chord.append(a)
        chord = np.concatenate(chord)
        # Positive control for the limiter, never used to score a route.
        piano.reset()
        hot = np.empty((4096, 2), dtype=np.float32)
        piano.process_into(hot, [Event.on(0, k, 127) for k in range(21, 109)])
        if not all(np.isfinite(x).all() for x in (samples, chord, hot)):
            raise ArithmeticError("nonfinite output")
        with output.open("xb") as stream:
            np.savez(stream, tones=samples, pairs=pairs, chord=chord, hot=hot,
                     sha=digest(path), backend=piano.state()["backend"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("product", type=Path)
    ap.add_argument("probe", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--backend", default="auto", choices=("auto", "sse2"))
    ap.add_argument("--child", type=int, choices=(-1, *MASKS), help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.child is not None:
        sources(args.root)
        path = args.product if args.child < 0 else args.probe
        run(path, args.out/f"{args.child}.npz", args.backend)
        return
    args.out.mkdir()

    def collect(mask):
        cmd = [sys.executable, "-X", "utf8", "-B", "-m", __spec__.name, *sys.argv[1:],
               "--child", str(mask)]
        env = dict(os.environ, R107_OMIT=str(max(0, mask)), OPENBLAS_NUM_THREADS="1",
                   MKL_NUM_THREADS="1", OMP_NUM_THREADS="1")
        subprocess.run(cmd, env=env, check=True, timeout=600)
        return mask

    with ThreadPoolExecutor(args.workers) as workers:
        for mask in workers.map(collect, (-1, *MASKS)):
            print(mask, flush=True)


if __name__ == "__main__":
    main()
