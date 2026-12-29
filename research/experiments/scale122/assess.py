"""R122. Examine each geometry in its own process. Development splits only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import os
from pathlib import Path

import numpy as np

from research.experiments.voicing07.attack import spectra
from research.experiments.voicing07.collect import field, sources
from research.framework.render import Batch


def evaluate(entry, engine):
    source, key, v, path, expected = entry
    digest = field.sha(path)
    if expected and digest != expected:
        raise ValueError("Unexpected recording")
    rate, wave = field.read(path)
    target = field.analyze(rate, wave)
    start = field.align(rate, wave)[0]
    ref = spectra(start, rate, key)
    rendered, y = engine.tone(key, v)
    fs = engine.descriptor["rate"]
    actual = field.analyze(fs, y)
    aligned = field.align(fs, y)[0]
    spec = spectra(aligned, fs, key)
    error = field.compare(target, actual)
    partial = ref[1:3, 4:] > -40
    h = abs(spec[1:3, 4:] - ref[1:3, 4:])[partial]
    return dict(source=source, key=key, velocity=v, recording=digest, synthesis=rendered,
                body_level=actual["level_dbfs"], onset=actual["onset"],
                tip=spec[0, 0]-ref[0, 0], energy=spec[1, 0]-ref[1, 0],
                air=spec[1, 3]-ref[1, 3], harm=h.mean() if len(h) else "",
                **error)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("recordings", type=Path)
    parser.add_argument("table", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--sha256")
    args = parser.parse_args()
    digest = field.sha(args.library)
    if args.sha256 and digest.lower() != args.sha256.lower():
        raise ValueError("Unexpected engine")
    sources(args.recordings)
    engine = Batch(args.library)
    print("library", digest, "R122_SCALE", os.getenv("R122_SCALE", "J"), flush=True)
    entries = [e for s in ("dev", "b1") for e in field.entries(s)]
    with args.table.open("x", encoding="utf8", newline="") as dest:
        with ThreadPoolExecutor(args.workers) as pool:
            for i, row in enumerate(pool.map(lambda e: evaluate(e, engine), entries)):
                if i == 0:
                    w = csv.DictWriter(dest, fieldnames=list(row))
                    w.writeheader()
                w.writerow(row)
    print("entries", len(entries))


if __name__ == "__main__":
    main()
