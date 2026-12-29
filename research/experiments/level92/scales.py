"""Uniform-velocity steps. One common peak trim per whole exercise, no key-wise gain."""
import argparse
import json
from pathlib import Path
import subprocess

import numpy as np
import soundfile as sf

from research.experiments.level92.measure import RATE
from research.framework.native import Engine, Event, Library


def scales(piano, dest):
    for k, v, soft in ((29, 32, 127), (41, 32, 127), (59, 32, 0), (71, 13, 64)):
        keys = list(range(k-3, k+3)) + list(range(k+1, k-4, -1))
        events = [Event.cc(0, 67, soft)]
        step = round(.255 * RATE)
        for i, note in enumerate(keys):
            events.extend([Event.on(i*step, note, v), Event.off(i*step+round(.209*RATE), note)])
        piano.reset()
        x = piano.render(round(3.15*RATE), events)
        gain = .67/float(np.max(np.abs(x)))
        print(k, keys, 'gain', round(gain, 4))
        sf.write(dest/f'steps-{k}.wav', x*gain, RATE, subtype='PCM_24')


def count(exe, scores):
    for path in sorted(scores.glob('*.piano')):
        soft, total = 0, 0
        bass, mid = [], []
        for row in subprocess.check_output([exe, 'events', path.name], cwd=path.parent).splitlines():
            time, kind, k, v = json.loads(row)
            if kind == 2 and k == 67:
                soft = v
            if kind == 1:
                total += 1
                if soft > 64 and 29 <= k <= 40:
                    bass.append((time, k, v, soft))
                if k in (58, 59, 70, 71) and v <= 45:
                    mid.append((time, k, v))
        print(path.stem, total, 'bass', len(bass), bass[:1], 'middle', len(mid), mid[:1])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('library', type=Path)
    p.add_argument('exe', type=Path)
    p.add_argument('out', type=Path)
    args = p.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    with Engine(Library(args.library)) as piano:
        scales(piano, args.out)
    count(args.exe.resolve(), Path('examples'))


if __name__ == '__main__':
    main()
