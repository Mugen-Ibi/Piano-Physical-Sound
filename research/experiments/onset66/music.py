"""R66. Check complete examples, excerpt synthetic pairs and summarize MAPS chords."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.io.wavfile import write
from scipy.signal import resample_poly

from research.experiments.voicing07.collect import Batch, field

ROOT = Path('artifacts')
ENGINES = ('J', 'S')
EXCERPTS = {'touch': 0, 'prism': 11, 'echo': 24}


def compare(song):
    files = [ROOT/name/(song+'.wav') for name in ENGINES]
    waves = [field.read(path, seconds=90) for path in files]
    assert waves[0][0] == waves[1][0] == 48000
    a, b = [x for _, x in waves]
    assert a.shape == b.shape and a.shape[0] < 90*48000
    assert np.isfinite(a).all() and np.isfinite(b).all()

    def db(x):
        return field.db(np.mean(x*x))

    return dict(frames=len(a), sha=list(map(field.sha, files)), peaks=[abs(x).max() for x in (a, b)],
                rms_change=db(b)-db(a), diff_db=db(b-a)-db(a))


def packet(folder, name, signals):
    clips = []
    for y in signals:
        x = resample_poly(y.mean(axis=1), 1, 2)
        x[-960:] *= np.linspace(1, 0, 960)
        clips.extend([x/np.std(x), np.zeros(4800)])
    wave = np.concatenate(clips)
    path = folder/(str(name)+'.wav')
    write(path, 24000, np.rint(wave*29000/np.max(abs(wave))).astype('<i2'))
    return field.sha(path)


def listen(folder):
    folder.mkdir(exist_ok=False)
    synth = [Batch(ROOT/tag/'v.dll') for tag in ENGINES]
    result = {}
    for key in (36, 48, 60, 66, 74):
        result[str(key)] = packet(folder, key, [model.tone(key, 102, 1.6)[1] for model in synth])
    for name, start in EXCERPTS.items():
        result[name] = packet(folder, name, [field.read(ROOT/tag/(name+'.wav'), seconds=start+4)[1][start*48000:]
                                             for tag in ENGINES])
    return result


def maps():
    rows = [json.loads((ROOT/tag/'formal/maps/results.json').read_text('utf8'))['rows'] for tag in ENGINES]
    pairs = list(zip(*rows, strict=True))
    assert len(pairs) == 402 and all(j['id'] == s['id'] for j, s in pairs)
    hashes = [sha256('\n'.join(r['synth'] for r in group).encode()).hexdigest() for group in rows]
    groups = dict(synth=hashes, changed=sum(j['synth'] != s['synth'] for j, s in pairs))
    for name, prefix in [('chords', 'P'), ('repeat', 'RE')]:
        selected = [(j, s) for j, s in pairs if j['style'].startswith(prefix)]
        row = dict(n=len(selected), flags_changed=sum(j['flags'] != s['flags'] for j, s in selected))
        for metric in ('spectrum_mae', 'envelope_mae', 'attack', 'air_mae', 'off_150', 'rise_mae'):
            values = [[x['delta'][metric] for x in pair] for pair in selected
                      if all(metric in x['delta'] for x in pair)]
            if values:
                row[metric] = np.mean(np.abs(values), axis=0).round(6).tolist()
        groups[name] = row
    return groups


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packets', type=Path)
    args = parser.parse_args()
    if args.packets:
        print(json.dumps(listen(args.packets), allow_nan=False))
    else:
        print(json.dumps(dict(maps=maps(), songs={x: compare(x) for x in EXCERPTS}), allow_nan=False))
