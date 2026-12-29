"""R62: whole-performance, keyboard and action controls. No playback."""

import argparse
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from research.framework import render
from research.framework.native import Engine, Event, Library
from .panel import NAMES, RATE, digest, save


def exe(t, name):
    return Path('build-'+t)/'Release'/(name+'.exe')


def distribution(x):
    values = np.asarray(x)
    return dict(n=len(x), mean=values.mean(), abs_p50_p95_max=np.percentile(abs(values), [50, 95, 100]).tolist())


def change(tracks, frame, rate):
    a, b = frame + round(.005*rate), frame + round(.050*rate)
    left, right = [np.mean(np.square(s[a:b], dtype=float)) for s in tracks]
    if not (0 < left < np.inf and 0 < right < np.inf):
        raise ValueError('Silent or nonfinite')
    return 10*np.log10(right/left)


def music(out):
    score = Path('examples/moonlight-iii.piano')
    listing = [subprocess.check_output([exe(t, 'atelier'), 'notes', score]) for t in NAMES]
    if listing[0] != listing[1]:
        raise ValueError('Changed interpretation')
    paths = [out/(t+'.wav') for t in NAMES]
    tracks = []
    for t, path in zip(NAMES, paths, strict=True):
        if not path.exists():
            subprocess.run([exe(t, 'render'), score, path], check=True)
        rate, samples = wavfile.read(path)
        if rate != RATE or samples.dtype != np.int32:
            raise ValueError('Expected PCM24')
        tracks.append(samples)
    seen, rows = {}, []
    for line in listing[0].splitlines():
        i, time, key, velocity = json.loads(line)
        gap = time - seen.get(key, -1)
        if gap <= .260:
            db = change(tracks, render.frame_at(time), RATE)
            rows.append([i, time, key, velocity, gap, db])
        seen[key] = time
    save(out/'music.json', rows)
    return dict(score=digest(score), audio=[digest(p) for p in paths], rows=digest(out/'music.json'),
                summary=distribution([r[-1] for r in rows]), max_change=max(rows, key=lambda r: abs(r[-1])),
                weak=distribution([r[-1] for r in rows if r[3] < 60]),
                medium_strong=distribution([r[-1] for r in rows if r[3] >= 60]))


def grid(out):
    result = {}
    for rate, impl in [(44100, 'sse2'), (48000, 'avx2'), (96000, 'avx2')]:
        models = [Engine(Library(exe(t, 'atelier_engine').with_suffix('.dll').resolve()), rate, impl)
                  for t in NAMES]
        voices = [[k] for k in range(21, 109)] + [[25, 48, 62, 77, 90], [35, 41, 60, 70, 101]]
        details = []
        for keys in voices:
            frames = [round(rate*t*.001) for t in (0, 190, 310, 390, 470, 590, 670, 860, 940, 1020, 1140)]
            speeds = [74, 14, 14, 14, 47, 47, 47, 74, 74, 112, 112]
            events = []
            for i, (start, speed) in enumerate(zip(frames, speeds, strict=True)):
                if i in (3, 6, 8):
                    events.append(Event.cc(start, 64, {3: 64, 6: 127, 8: 0}[i]))
                events.extend(Event.on(start, k, speed) for k in keys)
                events.extend(Event.off(start+round(.04*rate), k) for k in keys)
            for m in models:
                m.reset()
            tracks = [render.schedule(m, round(1.3*rate), events) for m in models]
            if not np.array_equal(tracks[0][:frames[1]], tracks[1][:frames[1]]) or not np.isfinite(tracks).all():
                raise ValueError('Initial chord changed or nonfinite')
            details.extend([keys, speed, change(tracks, f, rate)] for speed, f in zip(speeds[1:], frames[1:], strict=True))
        for m in models:
            m.close()
        save(out/(str(rate)+'.json'), details)
        result[rate] = {v: distribution([r[2] for r in details if r[1] == v and len(r[0]) == 1])
                        for v in sorted(set(speeds))}
        result[rate]['chords'] = distribution([r[2] for r in details if len(r[0]) > 1])
    return result


def timing(out):
    result = {}
    for keys in (8, 24, 88):
        records = {t: [] for t in NAMES}
        for i in range(4):
            for t in NAMES[::1 if i % 2 == 0 else -1]:
                base = out/f'{t}-{keys}-{i}'
                raw = subprocess.check_output([exe(t, 'fastaction'), 'measure', '48000', '96',
                                               str(keys), '96', base.with_suffix('.raw')])
                base.with_suffix('.txt').write_bytes(raw)
                lines = raw.splitlines()
                hz = int(lines[0].split()[0])
                records[t].extend([int(r.split()[0]), 1000*int(r.split()[3])/hz] for r in lines[2:])
        result[keys] = {}
        for t in NAMES:
            cycles, ms = np.array(records[t]).T
            result[keys][t] = dict(n=len(ms), cycles=np.median(cycles), ms=np.median(ms),
                                   p95=np.percentile(ms, 95), over2ms=int(sum(ms>2)))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    save(args.out/'controls.json', dict(music=music(args.out), grid=grid(args.out), timing=timing(args.out)))
