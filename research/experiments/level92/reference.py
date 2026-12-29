"""Paired adjacent level distributions, historical BiVib B1 (open grand) only."""
import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from research.experiments.level92.measure import RATE, sha
from research.experiments.voicing07.collect import field, sources
from research.framework.native import Engine, Library


def aligned(rate, y):
    x, _, _ = field.align(rate, y.astype(np.float64, copy=False))
    return float(field.db(np.mean(x[round(.02*rate):round(.20*rate)] ** 2)))


def describe(a):
    a = np.array(a)
    return dict(n=len(a), signed_med=round(float(np.median(a)), 4),
                abs_p50_p95_max=np.percentile(abs(a), [50, 95, 100]).round(4).tolist(),
                over4=int(np.count_nonzero(abs(a) >= 4)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sources(args.source)
    levels, dual = {}, []
    with Engine(Library(args.library)) as piano:
        for _, key, velocity, path, _ in field.entries('b1'):
            with sf.SoundFile(path) as f:
                if f.samplerate != 96000 or f.channels != 2:
                    raise ValueError('Expected original stereo B1')
                x = f.read(f.samplerate * 3)
                if np.array_equal(x[:, 0], x[:, 1]):
                    dual.append([key, velocity])
                    continue
                levels[key, velocity] = (aligned(f.samplerate, x),
                                         aligned(RATE, piano.tone(key, velocity)))
    steps = {(k, v): np.subtract(pair, levels[k-1, v])
             for (k, v), pair in levels.items() if (k-1, v) in levels}
    out = {}
    for first, last in [(21, 108), (21, 41), (52, 76), (28, 29), (40, 41), (58, 59), (70, 71)]:
        for low, high in [(12, 111), (12, 34), (45, 111)]:
            a = [pair for (key, v), pair in steps.items() if first < key <= last and low <= v <= high]
            out[f'{first}-{last} v{low}-{high}'] = dict(zip(('b1', 'J'), map(describe, zip(*a))))
    report = dict(library=sha(args.library), matched=len(levels), excluded_identical_channels=dual,
                  steps=len(steps), cc67=0, aligned_db=out)
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, indent=1)
        f.write('\n')
    print(len(levels), dual, len(steps))


if __name__ == '__main__':
    main()
