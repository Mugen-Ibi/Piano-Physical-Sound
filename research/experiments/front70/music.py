"""R70 private synthetic listening pairs and development repertoire checks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import random

import numpy as np

from research.experiments.listening07.blind import pair, save
from research.experiments.voicing07.collect import field
from research.experiments.voicing07.report import performances
from research.framework.native import Engine


def study(j, f, version):
    dest = Path(f'artifacts/{version}/duo')
    tags = 'J'+version
    dest.mkdir()
    rng = random.Random(417520 if version == 'F' else 733882)
    root = [Path('artifacts')/tag for tag in tags]
    rows = []

    def packet(name, audio):
        waves, gains = pair(*audio)
        order = [0, 1]
        rng.shuffle(order)
        hashes = [save(dest/f'{name}-{c}.wav', waves[i]) for c, i in zip('AB', order, strict=True)]
        rows.append(dict(name=name, AB=''.join(tags[i] for i in order), gains=gains, sha_AB=hashes))

    for k in (36, 48, 60, 66, 74):
        packet(str(k), [m.tone(k, 102, 1.6).astype(float) for m in (j, f)])

    def power(x):
        return field.db(np.mean(x*x))

    songs = {}
    for name, sec in (('touch', 0), ('prism', 11), ('echo', 24)):
        paths = [p/f'{name}.wav' for p in root]
        parts = [field.read(p, seconds=90) for p in paths]
        a, b = samples = [r[1] for r in parts]
        if a.shape != b.shape or len(a) >= 90*48000 or any(r[0] != 48000 for r in parts):
            raise ValueError('Render mismatch')
        packet(name, [x[sec*48000:sec*48000+153600] for x in samples])
        songs[name] = dict(frames=len(a), start=sec, sha=[field.sha(p) for p in paths],
                           peak=[abs(x).max() for x in samples], delta_db=power(b)-power(a),
                           residual_db=power(b-a)-power(a), mono_db=[power(x.mean(axis=1))-power(x) for x in samples])
    maps = [json.loads((p/'formal/maps/results.json').read_text(encoding='utf8')) for p in root]
    results = []
    for data in maps:
        result = performances(maps[0], data)
        result['digest'] = sha256(''.join(r['synth'] for r in data['rows']).encode()).hexdigest()
        for group in ('NO-up', 'NO-down', 'chord'):
            summary = data['summary'][group]
            result[group] = dict(result.get(group, {}), n=summary['n'], **{
                k: summary['all'][k]['mae'] for k in ('attack', 'side_mae', 'off_150')})
        results.append(result)
    return dict(order=tags, songs=songs, maps=results, pairs=rows)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', choices=('F', 'G'))
    args = parser.parse_args()
    version = args.version
    with Engine('artifacts/J/v.dll') as before, Engine(f'artifacts/{version}/v.dll') as after:
        print(json.dumps(study(before, after, version), allow_nan=False))
