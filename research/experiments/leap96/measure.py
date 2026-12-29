"""Check two performances from the start. Use the .piano exports and the shipped CLI."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np
import soundfile as sf

from research.experiments.leap96.perform import SOURCE, transfer

LANDINGS = [(41, 60.721914, 76, 68), (42, 62.231945, 71, 55),
            (105, 154.416169, 76, 68), (106, 155.862344, 71, 55),
            (199, 297.880270, 69, 61), (200, 299.364531, 64, 48)]
SAMPLES = [(58.55, 65.), (152.3, 158.6), (295.75, 302.1)]


def stream(exe, score):
    raw = subprocess.check_output([exe, 'events', score.name], cwd=score.parent)
    return [tuple(json.loads(row)) for row in raw.splitlines()]


def handoff(rows, time, source, target):
    def find(kind, key, tolerance):
        stamps = [t for t, event, k, v in rows if event == kind and k == key and abs(t-time) < tolerance]
        if len(stamps) != 1:
            raise ValueError((time, key, stamps))
        return stamps[0]
    off = find(0, source, .18)
    on = find(1, target, .01)
    cc = [v for t, event, k, v in rows if event == 2 and k == 64 and t < off]
    return [round(1000*(on-off), 4), cc[-1] if cc else 0]


def compare(path_a, path_b, start, end):
    ys = []
    for path in (path_a, path_b):
        y, rate = sf.read(path, start=round(48000*start), stop=round(48000*end))
        if rate != 48000 or len(y) != round(48000*end)-round(48000*start):
            raise ValueError('Incomplete excerpt')
        ys.append(y)
    a, b = ys
    def level(x):
        return 10*np.log10(np.mean(x*x)+1.e-30)
    return np.round([level(a), level(b), level(a-b), level(a-b)-level(a)], 5).tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cli', 'trial', 'base_wave', 'trial_wave', 'out'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if ''.join(transfer()).encode('utf8') != args.trial.read_bytes():
        raise ValueError('Unexpected trial score')
    a, b = [stream(args.cli.resolve(), score) for score in (SOURCE, args.trial)]
    for diff in (Counter(a)-Counter(b), Counter(b)-Counter(a)):
        if diff.total() != 12 or any(event != 0 for _, event, _, _ in diff):
            raise ValueError('Other events changed')
    if len(a) != 32897 or len(b) != len(a):
        raise ValueError('Unexpected event count')
    def region(start, end):
        return compare(args.base_wave, args.trial_wave, start, end)
    rows = []
    for roll, t, src, dst in LANDINGS:
        pairs = [[handoff(r, t, src+offset, dst+offset) for offset in (0, 12)] for r in (a, b)]
        rows.append(dict(roll=roll, time=t, gap_and_cc64=pairs, before=region(t-.17, t), after=region(t, t+.17)))
        print(roll, pairs)
    files = {}
    for name, wave in [('D', args.base_wave), ('leap', args.trial_wave)]:
        info = sf.info(wave)
        if (info.frames, info.channels, info.subtype) != (19899454, 2, 'PCM_24'):
            raise ValueError('Expected 48 kHz stereo, whole movement')
        files[name] = sha256(wave.read_bytes()).hexdigest()
    report = dict(frames=19899454, events=len(a), changed_off=12, hashes=files,
                  handoff=rows, excerpts=[region(t, u) for t, u in SAMPLES])
    print(report['excerpts'])
    with args.out.open('x', encoding='utf8', newline='\n') as f:
        json.dump(report, f, allow_nan=False, separators=(',', ':'))
        f.write('\n')


if __name__ == '__main__':
    main()
