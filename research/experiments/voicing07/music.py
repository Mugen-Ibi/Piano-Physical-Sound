"""Measure the original Steps of Light performance with its pedal history intact."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np

from .collect import ROOT, field


def measure(folder):
    rows = subprocess.check_output([folder/'atelier.exe', 'notes', ROOT/'examples/steps.piano']).splitlines()
    notes = [json.loads(line) for line in rows]
    rate, x = field.read(folder/'steps.wav', seconds=60)
    levels = []
    for _, time, key, _ in notes:
        if key < 74:
            continue
        # Chords have more than one key. Include only the upper note per onset.
        if any(other[1] == time and other[2] > key for other in notes):
            continue
        def level(start, stop):
            y = x[round((time+start)*rate):round((time+stop)*rate)]
            return float(field.db(np.mean(y*y)))
        levels.append([time, key, level(0, .008), level(.003, .048), level(.04, .12)])
    return notes, dict(sha=field.sha(folder/'steps.wav'), levels=levels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs='+', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    notes = None
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        for folder in args.folders:
            events, report = measure(folder)
            if notes is not None and events != notes:
                raise ValueError('Different performance')
            notes = events
            print(json.dumps(report, allow_nan=False, separators=(',', ':')), file=out)


if __name__ == '__main__':
    main()
