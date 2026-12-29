"""Fixed-rate hammer diagnostic. No excerpts of external audio or MIDI."""

import argparse
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from research.framework import render
from research.framework.native import Engine, Event, Library
from .panel import NAMES, RATE, digest, save


def steady(engine, key, velocity, gap):
    events = []
    starts = np.arange(16)*round(gap*RATE/1000)
    for frame in starts:
        events.extend([Event.on(int(frame), key, velocity), Event.off(int(frame)+1920, key)])
    engine.reset()
    track = render.schedule(engine, int(starts[-1])+RATE//2, events)
    x = track.astype(float)
    db = np.array([10*np.log10(np.mean(x[t+240:t+2400]**2)) for t in starts])
    return track, db[-10:].mean()-db[0], db[-10:].std()


def main(out):
    out.mkdir(parents=True)
    # A neutral, fixed test beyond the accelerating R48 gestures.
    libs = [Library(Path('build-'+t+'/Release/atelier_engine.dll').resolve()) for t in NAMES]
    models = [Engine(lib, RATE, 'avx2') for lib in libs]
    rows, table = [], []
    for velocity in (32, 47, 74, 112):
        for gap in (100, 175):
            for key in (29, 38, 49, 58, 64, 70, 77, 83, 92, 100):
                (a, p, q), (b, u, v) = [steady(m, key, velocity, gap) for m in models]
                if not np.array_equal(a[:4800], b[:4800]):
                    raise ValueError('First strike changed')
                rows.append([velocity, gap, key, p, u, q, v])
                if gap == 100 and (key, velocity) in ((58, 32), (77, 47), (70, 74)):
                    # Common gain within each pair, including the initial strike.
                    gain = .45/max(abs(a).max(), abs(b).max())
                    for name, signal in zip(NAMES, (a, b), strict=True):
                        sf.write(out/f'k{key}-v{velocity}-{name}.wav', gain*signal, RATE, subtype='PCM_24')
            _, _, _, p, u, q, v = np.array(rows[-10:]).T
            table.append(dict(velocity=velocity, gap_ms=gap, change_db=np.mean(u-p),
                              sd_db=[np.mean(q), np.mean(v)], increased=int(sum(v>q))))
    for m in models:
        m.close()
    save(out/'rows.json', rows)
    save(out/'steady.json', dict(rows=digest(out/'rows.json'), summary=table,
                                 wav={p.name: digest(p) for p in sorted(out.glob('*.wav'))}))


def ablate(out, root):
    from concurrent.futures import ThreadPoolExecutor
    from . import panel as p
    c = p.c
    c.m.maps.ROOT = root/'build-rd-ref/maps'
    c.c.BASELINE = root/'out/rd07/mapsdevr32'
    models = [render.Batch(Path('build-'+t+'/Release/atelier_engine.dll').resolve(), backend='avx2')
              for t in ('base', 'freeze')]
    rows = [r for r in c.panels()['r32']['rows'] if r['style']=='RE']
    with ThreadPoolExecutor(3) as pool:
        records = list(pool.map(lambda r: p.pair(r, models), rows))
    save(out/'frozen.json', records)
    save(out/'ablation.json', dict(dll=digest('build-freeze/Release/atelier_engine.dll'),
                                   rows=digest(out/'frozen.json'), scores=p.summary(records)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    parser.add_argument('--ablate', type=Path)
    args = parser.parse_args()
    if args.ablate:
        ablate(args.out, args.ablate.resolve())
    else:
        main(args.out)
