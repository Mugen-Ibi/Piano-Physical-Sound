"""R67. Within-development MAPS, unchanged performances and private synthetic pairs."""
import json
from pathlib import Path

import numpy as np

from research.experiments.listening07.blind import pair, save
from research.experiments.voicing07.collect import field
from research.experiments.voicing07.report import performances
from research.framework.native import Engine

ROOT = Path('artifacts')
PAIR = ROOT/'pairs'


def packet(name, samples):
    audio, gains = pair(*samples)
    digests = [save(PAIR/f'{name}-{t}.wav', x) for t, x in zip('JD', audio, strict=True)]
    return dict(gains=gains, sha=digests)


def song(name, start):
    paths = [ROOT/tag/f'{name}.wav' for tag in 'JD']
    tracks = [field.read(p, seconds=90) for p in paths]
    j, d = (t[1] for t in tracks)
    if not all(t[0] == 48000 for t in tracks) or j.shape != d.shape or len(j) >= 90*48000:
        raise ValueError('Mismatched performances')

    def power(x):
        return field.db(np.mean(x*x))

    def describe(x):
        clean = x[:len(x)//9600*9600].reshape(-1, 9600, 2)
        full = field.db(np.mean(clean**2, axis=(1, 2)))
        mono = field.db(np.mean(clean.mean(axis=2)**2, axis=1))
        return full, mono-full

    levels, loss = (np.array(z) for z in zip(describe(j), describe(d)))
    mask = levels[0] > levels[0].max()-35
    diff = np.where(mask, loss[1]-loss[0], np.inf)
    return dict(frames=len(j), peak=[float(abs(x).max()) for x in (j, d)],
                sha=[field.sha(p) for p in paths], delta_db=power(d)-power(j),
                residual_db=power(d-j)-power(j), mono_db=[power(x.mean(axis=1))-power(x) for x in (j, d)],
                worst_fold_change_db=diff.min(), worst_ms=int(diff.argmin())*200,
                start=start, pair=packet(name, [x[start*48000:start*48000+153600] for x in (j, d)]))


def main():
    PAIR.mkdir()
    maps = [json.loads((ROOT/tag/'formal/maps/results.json').read_text(encoding='utf8')) for tag in 'JD']
    results = [performances(maps[0], report) for report in maps]
    pedal = {}
    for group in ('NO-up', 'NO-down', 'chord-up', 'chord-down'):
        if group in maps[0]['summary']:
            rows = [m['summary'][group] for m in maps]
            pedal[group] = dict(n=rows[0]['n'], **{k: [r['all'][k]['mae'] for r in rows]
                                                   for k in ('attack', 'side_mae', 'off_150')})
    songs = {name: song(name, start) for name, start in (('touch', 0), ('prism', 11), ('echo', 24))}
    with Engine(ROOT/'J/v.dll') as j, Engine(ROOT/'D/v.dll') as d:
        notes = {k: packet(k, [e.tone(k, 102, 1.6).astype(float) for e in (j, d)])
                 for k in (36, 48, 60, 66, 74)}
    print(json.dumps(dict(order=['J', 'D'], maps=results, pedal=pedal, songs=songs, notes=notes),
                     indent=1, allow_nan=False))


if __name__ == '__main__':
    main()
