"""Order-reversed development pilot of key releases, repeats and random chords.

Uses dev only, with identical paired PCM under the two orders. Never creates
an eartrial confirm directory. No listening answers are generated here.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import random
import secrets

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import eartrial as ear
from eartrial import digest, require, read_json, write_json
import field_study as field
import maps_study as maps
import maps_notes as notes

FMT = dict(ear.FORMAT, seconds=1.5)
# Each group has three named pitch regions. Last two events are
# separate dropout checks. Chord labels apply to the median key.
SLOTS = (
    ('NO', 33, 39, 1), ('NO', 59, 75, 0), ('NO', 94, 110, 0),
    ('ST', 34, 108, 0), ('ST', 64, 40, 1), ('ST', 91, 72, 0),
    ('RE', 29, 74, 0), ('RE', 56, 35, 1), ('RE', 90, 110, 1),
    ('P', 40, 63, 1), ('P', 57, 81, 0), ('P', 81, 70, 1),
    ('NO', 68, 103, 1), ('P', 57, 60, 0))


def region(k):
    return 'low' if k < 48 else 'mid' if k < 72 else 'high'


def select(baseline):
    require(baseline['split'] == 'dev' and not baseline['options'], 'expected baseline dev')
    result, used = [], set()
    for style, key, velocity, pressed in SLOTS:
        options = []
        for r in baseline['rows']:
            if r['id'] in used or r['flags'] or not r['style'].startswith(style):
                continue
            k = np.median(r['keys'])
            v = np.median(r['velocities'])
            if region(k) != region(key) or min(r['velocities']) < 15:
                continue
            distance = abs(k-key) / 12 + abs(v-velocity) / 24 + .7*(bool(pressed) != r['pedal'])
            options.append((distance, r['id']))
        require(options, 'no eligible development event')
        name = min(options)[1]
        result.append(name)
        used.add(name)
    return result


def excerpt(path, checksum, onset, where):
    require(digest(path) == checksum, 'source audio changed')
    sr, x = field.read(path, seconds=9)
    require(x.ndim == 2 and x.shape[1] == 2 and np.isfinite(x).all(), 'invalid stereo file')
    y = sosfiltfilt(butter(3, 20, 'highpass', fs=sr, output='sos'), x, axis=0)
    start = round(sr*onset)
    count = round(sr*FMT['seconds'])
    require(0 <= start and start+count <= len(y), 'recording too short')
    wavfile.write(where, sr, y[start:start+count].astype('f'))


def reverse(first, dest):
    """Shuffle original units independently, swap each pair bit for bit."""
    lock = read_json(first/'commitment.json')
    p = first/'private/key.json'
    require(lock['mode'] == 'pilot' and digest(p) == lock['key'], 'only committed pilot material')
    key = read_json(p)
    require(key['mode'] == 'pilot' and key['format'] == FMT, 'pilot format changed')
    n = round(FMT['rate']*FMT['seconds'])
    m = round(FMT['rate']*FMT['gap'])
    seed = secrets.randbits(256)
    data = list(key['trials'].items())
    random.Random(seed).shuffle(data)
    run = secrets.token_hex(16)
    meta = dict(mode='pilot', run=run, format=FMT, seed=seed, trials={},
                provenance=dict(reversed_commitment=digest(first/'commitment.json'),
                                reversed_by=digest(Path(__file__))))
    dest.mkdir(parents=True, exist_ok=False)
    (dest/'private').mkdir()
    (dest/'public').mkdir()
    for i, (label, row) in enumerate(data):
        path = first/'public'/(label+'.wav')
        require(digest(path) == row['audio_sha256'], 'pilot audio changed')
        rate, audio = wavfile.read(path)
        require(rate == FMT['rate'] and audio.shape == (2*n+m, 2) and audio.dtype == np.int16
                and not np.any(audio[n:n+m]), 'invalid pair')
        label = f'{i+1:03d}'
        dest_file = dest/'public'/(label+'.wav')
        wavfile.write(dest_file, rate, np.concatenate([audio[n+m:], audio[n:n+m], audio[:n]]))
        correct = {'A': 'B', 'B': 'A'}[row['correct']]
        meta['trials'][label] = dict(row, correct=correct, audio_sha256=digest(dest_file))
    with (dest/'responses.csv').open('x', encoding='utf8', newline='') as fp:
        writer = csv.writer(fp)
        writer.writerow(ear.FIELDS)
        writer.writerows([label, '', '', '', run] for label in meta['trials'])
    write_json(dest/'private/key.json', meta)
    write_json(dest/'commitment.json', dict(run=run, mode='pilot', design=digest(ear.DESIGN),
               n=len(data), tool=digest(Path(__file__)), key=digest(dest/'private/key.json')))


def setup(baseline, source, first, second):
    old, new = (read_json(p/'results.json') for p in (baseline, source))
    selected = select(old)
    require(new['split'] == 'dev' and new['options'] == old['options'], 'dev only')
    perfs = {p.id: p for p in maps.inventory() if p.split == 'dev'}
    historic, current = ({r['id']: r for r in x['rows']} for x in (old, new))
    require(len(perfs) == len(old['rows']) == len(new['rows']) and
            set(perfs) == set(current) == set(historic), 'different source sets')
    entries = []
    for folder in (first, second):
        folder.mkdir(parents=True, exist_ok=False)
        ear.build(folder/'screen', 'screen', FMT,
                  [dict(kind='screen', stratum=task) for task in ear.SCREEN['tasks']], {})
    for j, name in enumerate(selected, 1):
        item, baseline_item, p = current[name], historic[name], perfs[name]
        require(item['real'] == baseline_item['real'] == p.hashes['wav']
                and item['midi'] == baseline_item['midi'] == p.hashes['mid']
                and item['offsets_ms'][0] == baseline_item['offsets_ms'][0], 'unmatched event')
        kind = 'target' if j <= len(SLOTS)-2 else 'positive'
        stratum = SLOTS[j-1][0]+'-'+region(np.median(item['keys']))+('-down' if p.pressed else '-up')
        entry = dict(unit=name, kind=kind, stratum=stratum)
        for i, side in enumerate(('real', 'synth') if kind == 'target' else ('real',)):
            file = (notes.ROOT/p.group if side == 'real' else source)/(name+'.wav')
            use = first/f'{side}-{j}.wav'
            excerpt(file, item[side], p.notes[0][0]+item['offsets_ms'][i]/1000, use)
            entry.update({side: str(use.resolve()), side+'_start': 0.})
        entries.append(entry)
    ear.build(first/'task', 'pilot', FMT, entries,
              dict(analysis=digest(source/'results.json'), baseline=digest(baseline/'results.json'),
                   generator=digest(Path(__file__)), engine=new['engine']))
    reverse(first/'task', second/'task')


def compare(first, second):
    one, two = (folder/'task' for folder in (first, second))
    results = []
    for folder in (one, two):
        meta, responses = ear.load_run(folder)
        require(meta['mode'] == 'pilot' and meta['format'] == FMT, 'expected matched pilots')
        values = {meta['trials'][r['trial']]['unit']: (r, meta['trials'][r['trial']]) for r in responses}
        require(len(values) == len(responses), 'duplicate event')
        results.append(values)
    require(meta['provenance']['reversed_commitment'] == digest(one/'commitment.json')
            and set(results[0]) == set(results[1]), 'unmatched pilots')
    tally = Counter()
    for name, (a, x) in results[0].items():
        b, y = results[1][name]
        require(x['kind'] == y['kind'] and x['stratum'] == y['stratum']
                and x['correct'] != y['correct'] and a['session'] != b['session'], 'order or session error')
        index = int(x['correct'] == a['choice']) + int(y['correct'] == b['choice'])
        label = ('both_wrong', 'same_position_'+a['choice'], 'both_right')[index]
        tally[(x['kind'], label)] += 1
    return {kind: {k: v for (g, k), v in tally.items() if g == kind} for kind in ('target', 'positive')}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('first', type=Path)
    parser.add_argument('second', type=Path)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--candidate', type=Path)
    args = parser.parse_args()
    if args.baseline and args.candidate:
        setup(args.baseline, args.candidate, args.first, args.second)
    elif not args.baseline and not args.candidate:
        print(json.dumps(compare(args.first, args.second), indent=2))
    else:
        parser.error('supply both measurement directories, or neither to compare responses')
