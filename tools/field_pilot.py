"""Generate fixed *development* listening pairs from a dev field_study run.

Local research only. No recording or processed clip may be packaged.
"""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import field_study as study

# Disjoint listening sessions, balanced pitch and velocity for the Iowa part.
SETS = (
    [(k, 102) for k in (26, 38, 50, 62, 74, 95)] +
    [(33, 32), (36, 116), (48, 76), (60, 32), (72, 116), (84, 76)],
    [(k, 102) for k in (30, 42, 54, 66, 78, 90)] +
    [(24, 76), (33, 116), (45, 32), (57, 76), (81, 116), (93, 32)])


def excerpt(path, onset, target):
    rate, raw = study.read(path)
    audio = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    start = round(rate*onset)
    # Use the same onset detector and identical slice for both sources.
    audio = audio[start:start+round(2.5*rate)]
    if not np.isfinite(audio).all() or len(audio) != round(2.5*rate):
        raise ValueError(path)
    wavfile.write(target, rate, audio.astype(np.float32))


def setup(source, folder, index):
    report = json.loads((source/'field.json').read_text(encoding='utf8'))
    if report['split'] != 'dev':
        raise ValueError('Use only known development materials for this study')
    material = {(k, v): path for _, k, v, path, _ in study.entries('dev')}
    rows = {(r['key'], r['velocity']): r for r in report['rows']}
    folder.mkdir(parents=True, exist_ok=False)
    manifest = folder/'pairs.csv'
    with manifest.open('x', encoding='utf8', newline='') as f:
        w = csv.writer(f)
        w.writerow(['unit', 'stratum', 'real', 'synth'])
        for k, v in SETS[index]:
            pair = rows[k, v]
            a, b = material[k, v], source/f'{k}-{v}.wav'
            if study.sha(a) != pair['source'] or study.sha(b) != pair['synth']:
                raise ValueError('Material changed')
            real, synth = f'r{k}-{v}.wav', f's{k}-{v}.wav'
            excerpt(a, pair['ref_onset'], folder/real)
            excerpt(b, pair['synth_onset'], folder/synth)
            region = 'low' if k < 45 else 'mid' if k < 76 else 'high'
            w.writerow([f'key{k}v{v}', pair['instrument']+'-'+region, real, synth])
    for command in (['screen', folder/'screen', '--repeats', '1'],
                    ['prepare', manifest, folder/'task', '--controls', '2']):
        subprocess.run([sys.executable, Path(__file__).with_name('eartrial.py'), *command], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('folder', type=Path)
    parser.add_argument('set', type=int, choices=[1, 2])
    p = parser.parse_args()
    setup(p.source, p.folder, p.set-1)
