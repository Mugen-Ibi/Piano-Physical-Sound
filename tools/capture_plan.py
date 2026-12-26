"""Produce original MIDI probes for independently managed acoustic recordings.

No device I/O. A rehearsal can exercise the entire generation and rendering
path but cannot produce a confirmatory manifest. Consult docs/rd07/capture.md.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
from pathlib import Path
import random
import re
import secrets
import struct
import subprocess

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfiltfilt

import eartrial as ear
from eartrial import digest, read_json, require, write_json

VERSION = 1
PITCH = {'low': (21, 47), 'mid': (48, 71), 'high': (72, 108)}
DYNAMIC = {'pp': (25, 43), 'mf': (57, 83), 'ff': (96, 117)}
START_MS = 600
SR = 48000
LEAD = START_MS * SR // 1000
COUNT = ear.N + ear.POS['n']
TAKE_FIELDS = ['unit', 'instrument', 'group', 'expected_frame', 'real_sha256', 'rights_id', 'provenance_id']
MANIFEST = ['unit', 'stratum', 'kind', 'split', 'group', 'real', 'synth',
            'real_start', 'synth_start', 'real_sha256', 'synth_sha256']


def vlq(n):
    require(0 <= n < 1 << 28, 'invalid delta time')
    result = [n & 127]
    while n >= 128:
        n >>= 7
        result.append(128 | (n & 127))
    return bytes(reversed(result))


def midi(events):
    # 500 ticks per beat at 120 bpm. Exactly 1 ms per tick.
    track = bytearray(b'\x00\xff\x51\x03\x07\xa1\x20')
    previous = 0
    for at, status, a, b in sorted(events):
        require(0 <= a <= 127 and 0 <= b <= 127, 'invalid data byte')
        track.extend(vlq(at-previous))
        track.extend((status, a, b))
        previous = at
    track.extend(b'\x00\xff\x2f\x00')
    return b'MThd'+struct.pack('>IHHH', 6, 0, 1, 500)+b'MTrk'+struct.pack('>I', len(track))+track


def gesture(cell, key, rng):
    family, _, dynamic = cell.split('-')
    lo, hi = DYNAMIC[dynamic]
    main = rng.randint(lo, hi)
    events = []

    def note(k, delta, ms):
        velocity = main if k == key and delta == 0 else max(lo, min(hi, main+rng.randint(-7, 7)))
        start = START_MS + delta
        events.extend([[start, 144, k, velocity], [start+ms, 128, k, 64]])

    def chord():
        # Choose intervals independently of anatomical hand spans on a player piano.
        others = [key+s for s in (-19, -12, -9, -7, -5, -4, -3, 3, 4, 5, 7, 9, 12, 19)
                  if 21 <= key+s <= 108]
        return rng.sample(others, rng.randint(1, 4))

    if family == 'single':
        note(key, 0, 2850)
    elif family == 'poly':
        duration = rng.randint(550, 1310)
        for k in [key]+chord():
            note(k, 0, duration+rng.randint(-40, 40))
    elif family == 'release':
        note(key, 0, rng.randint(110, 780))
    elif family == 'repeat':
        moment = 0
        for i in range(rng.randint(3, 6)):
            step = rng.randint(152, 251)
            note(key, moment, step-rng.randint(54, 86))
            moment += step
    elif family == 'pedal':
        # Short arpeggiated interval groups with a common pedal release.
        events.extend([[START_MS+98, 176, 64, 127], [START_MS+rng.randint(1120, 1560), 176, 64, 0]])
        step = rng.randint(72, 158)
        for i, k in enumerate([key]+chord()):
            note(k, i*step, rng.randint(138, 309))
    else:
        raise ValueError(family)
    return main, sorted(events)


def probes(seed, instruments):
    require(len(instruments) in (1, 2, 4, 8, 16) and
            all(isinstance(i, str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', i) for i in instruments)
            and len(set(i.casefold() for i in instruments)) == len(instruments), 'invalid instrument IDs')
    rng = random.Random(seed)
    bank, seen = [], set()

    def add(kind, cell, k, instrument):
        for _ in range(128):
            v, events = gesture(cell, k, rng)
            token = sha256(midi(events)).hexdigest()
            if token not in seen:
                seen.add(token)
                bank.append(dict(kind=kind, stratum=cell, instrument=instrument,
                                 key=k, velocity=v, events=events, midi_sha256=token))
                return
        raise ValueError('could not generate distinct test events')

    for cell in ear.CELLS:
        family, register, _ = cell.split('-')
        lo, hi = PITCH[register]
        if family == 'release':
            hi = min(hi, 87)
        count = ear.D['per_cell']
        assignment = list(instruments)*(count//len(instruments))
        rng.shuffle(assignment)
        for k, instrument in zip(rng.sample(range(lo, hi+1), count), assignment, strict=True):
            add('target', cell, k, instrument)
    # Additional recordings, never the original or alternate cut of a target.
    cells = [c for c in ear.CELLS if c.split('-')[0] in ('repeat', 'poly', 'pedal')]
    for i, cell in enumerate(rng.sample(cells, ear.POS['n'])):
        add('positive', cell, rng.randint(*PITCH[cell.split('-')[1]]), instruments[i % len(instruments)])
    rng.shuffle(bank)
    for i, row in enumerate(bank):
        row['unit'] = f'u{i+1:04d}'
    require(len(bank) == COUNT == len(seen), 'unexpected sample count')
    return bank


def write_table(path, fields, records):
    with path.open('x', encoding='utf8', newline='') as fp:
        w = csv.DictWriter(fp, fieldnames=fields, lineterminator='\n')
        w.writeheader()
        w.writerows(records)


def create(folder, instruments, candidate, custody=None, practice_seed=7719):
    practice = custody is None
    seed = practice_seed if practice else secrets.randbits(256)
    bank = probes(seed, instruments)
    meta = dict(version=VERSION, practice=practice, instruments=instruments, seed=seed,
                candidate=digest(candidate), design=digest(ear.DESIGN), capture=digest(Path(__file__)),
                custody=None if practice else digest(custody), probes=bank)
    folder.mkdir(parents=True, exist_ok=False)
    for sub in ('midi', 'real', 'synth'):
        (folder/sub).mkdir()
    for row in bank:
        (folder/'midi'/(row['unit']+'.mid')).write_bytes(midi(row['events']))
    write_json(folder/'plan.json', meta)
    write_table(folder/'takes.csv', TAKE_FIELDS,
                ({'unit': r['unit'], 'instrument': r['instrument']} for r in bank))
    return digest(folder/'plan.json')


def checked(folder, candidate):
    data = read_json(folder/'plan.json')
    require(data['version'] == VERSION and data['candidate'] == digest(candidate)
            and data['design'] == digest(ear.DESIGN) and data['capture'] == digest(Path(__file__)),
            'capture implementation, design or candidate changed')
    bank = data['probes']
    require(bank == probes(data['seed'], data['instruments']), 'changed plan')
    for r in bank:
        require(digest(folder/'midi'/(r['unit']+'.mid')) == r['midi_sha256'], 'changed MIDI')
    return data


def render(folder, candidate, workers=2):
    data = checked(folder, candidate)
    exe = candidate.resolve(strict=True)
    units = [r['unit'] for r in data['probes'] if r['kind'] == 'target']
    require(not any((folder/'synth').iterdir()), 'non-empty synthesis directory')

    def one(unit):
        src, dest = Path('midi')/(unit+'.mid'), Path('synth')/(unit+'.wav')
        subprocess.run([exe, 'render', src, dest], cwd=folder, check=True, stdout=subprocess.DEVNULL)
        return digest(folder/dest)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        hashes = dict(zip(units, pool.map(one, units), strict=True))
    require(len(set(hashes.values())) == ear.N, 'duplicate synthesis')
    require(data['candidate'] == digest(candidate), 'candidate changed during rendering')
    write_json(folder/'rendered.json', dict(plan=digest(folder/'plan.json'), hashes=hashes))
    return len(hashes)


def origin(path, expected):
    rate, x = wavfile.read(path)
    require(rate == SR and x.ndim == 2 and x.shape[1] == 2 and x.dtype.kind in 'if',
            'native stereo 48 kHz WAV required')
    require(expected >= SR//2 and expected+SR//4 <= len(x), 'no timing reference')
    y = x.astype(np.float64)
    if x.dtype.kind == 'i':
        y *= 2.**(1-8*x.itemsize)
    require(np.isfinite(y).all() and np.max(np.abs(y)) < .99999, 'invalid or full-scale waveform')
    require(not np.array_equal(x[:, 0], x[:, 1]), 'dual mono recording')
    # Filter for detection only. The actual paired clips use unfiltered audio.
    z = sosfiltfilt(butter(3, 30, 'highpass', fs=SR, output='sos'), y, axis=0)
    power = np.mean(z**2, axis=1)
    noise = np.mean(power[expected-21600:expected-12000])
    i = expected - 1440
    bins = power[i:i+4704].reshape(-1, 48).mean(axis=1)
    peak = bins.max()
    require(peak > max(1.e-15, 100*noise), 'insufficient onset SNR')
    hits = np.flatnonzero(bins >= max(peak*.004, 10*noise))
    require(len(hits) and 0 < hits[0] < len(bins)-1, 'onset at edge')
    start = i+int(hits[0])*48
    require(start+round(ear.FORMAT['seconds']*SR) <= len(x), 'short recording')
    return start


def prepare_row(folder, item, take, hashes, seen):
    unit = item['unit']
    require(take['instrument'] == item['instrument'] and take['group'] and take['rights_id']
            and take['provenance_id'], f'{unit} missing provenance or wrong instrument')
    row = dict(unit=unit, stratum=item['stratum'], kind=item['kind'], split='unseen', group=take['group'])
    for side in (['real'] if item['kind'] == 'positive' else ['real', 'synth']):
        relative = f'{side}/{unit}.wav'
        path = folder/relative
        expected = int(take['expected_frame']) if side == 'real' else LEAD
        token = digest(path)
        require(token == (take['real_sha256'] if side == 'real' else hashes[unit]),
                f'{unit} {side} source changed')
        start = origin(path, expected)/SR
        clip, _ = ear.read_clip(path, start, ear.FORMAT)
        normalized = np.rint(ear.normalized(clip, ear.FORMAT)*1.e6).astype('<i8')
        for value in (token, sha256(normalized.tobytes()).hexdigest()):
            require(value not in seen, f'{unit} reused source or cut')
            seen.add(value)
        row.update({side: relative, side+'_start': f'{start:.9f}', side+'_sha256': token})
    return row


def manifest(folder, candidate, custody, ledger, plan_hash):
    data = checked(folder, candidate)
    require(not data['practice'] and data['custody'] == digest(custody),
            'rehearsal or different custody protocol')
    renders = read_json(folder/'rendered.json')
    require(plan_hash == digest(folder/'plan.json') == renders['plan'], 'plan changed')
    takes = ear.rows(folder/'takes.csv', TAKE_FIELDS)
    require(Counter(r['unit'] for r in takes) == Counter(r['unit'] for r in data['probes']),
            'wrong recording IDs')
    by_id = {r['unit']: r for r in takes}
    seen = set()
    rows = [prepare_row(folder, p, by_id[p['unit']], renders['hashes'], seen) for p in data['probes']]
    temp = folder/('preflight-'+secrets.token_hex(8)+'.csv')
    final = folder/'frozen.csv'
    require(not final.exists(), 'manifest already exists')
    write_table(temp, MANIFEST, rows)
    try:
        ear.manifest_entries(temp, True, ledger)
        temp.rename(final)
    finally:
        temp.unlink(missing_ok=True)
    return digest(final)


def audit(folder, candidate, workers):
    data = checked(folder, candidate)
    require(data['practice'], 'synthetic preflight is reserved for practice probes')
    record = read_json(folder/'rendered.json')
    require(record['plan'] == digest(folder/'plan.json'), 'different plan')

    def one(r):
        unit = r['unit']
        path = folder/'synth'/(unit+'.wav')
        require(digest(path) == record['hashes'][unit], 'changed synthesis')
        start = origin(path, LEAD)/SR
        x, _ = ear.read_clip(path, start, ear.FORMAT)
        token = sha256(np.rint(ear.normalized(x, ear.FORMAT)*1.e6).astype('<i8').tobytes()).hexdigest()
        # Atelier renders stereo PCM24. scipy reads its samples left-justified.
        peak = 20*np.log10(np.max(abs(x))/2**31)
        rms = 10*np.log10(np.mean((x/2**31)**2))
        return token, r['stratum'], [start*1.e3-START_MS, peak, rms]

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(one, [r for r in data['probes'] if r['kind'] == 'target']))
    require(len({r[0] for r in results}) == len(results) == ear.N, 'reused normalized synthesis')
    features = {}
    for family in [*ear.D['families'], 'all']:
        z = np.array([v for _, s, v in results if family == 'all' or s.split('-')[0] == family])
        stats = np.quantile(z, [0, .5, 1], axis=0).T.round(5).tolist()
        measurements = dict(zip(['delay_ms', 'peak_dbfs', 'rms_dbfs'], stats))
        features[family] = dict(n=len(z), measurements=measurements)
    write_json(folder/'practice.json', dict(practice=True, candidate=data['candidate'], seed=data['seed'],
               instruments=data['instruments'], plan=record['plan'], normalize_unique=len(results),
               quantiles=[0, .5, 1], synth_summary=features))
    return features['all']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest='command', required=True)
    for action in ('plan', 'render', 'audit', 'freeze'):
        p = actions.add_parser(action)
        p.add_argument('folder', type=Path)
        p.add_argument('candidate', type=Path)
        if action == 'plan':
            p.add_argument('--instruments', nargs='+', default=['practice'])
            p.add_argument('--custody', type=Path)
        if action in ('render', 'audit'):
            p.add_argument('--workers', type=int, choices=range(1, 9), default=2)
        if action == 'freeze':
            p.add_argument('--custody', type=Path, required=True)
            p.add_argument('--ledger', type=Path, required=True)
            p.add_argument('--plan-hash', required=True)
    args = parser.parse_args()
    if args.command == 'plan':
        require(not args.custody or args.instruments != ['practice'], 'specify real instrument IDs')
        print('practice' if not args.custody else 'capture',
              create(args.folder, args.instruments, args.candidate, args.custody))
    elif args.command == 'render':
        print('rendered', render(args.folder, args.candidate, args.workers))
    elif args.command == 'audit':
        print('practice', audit(args.folder, args.candidate, args.workers))
    else:
        print('preflight only', manifest(args.folder, args.candidate, args.custody, args.ledger, args.plan_hash))


if __name__ == '__main__':
    main()
