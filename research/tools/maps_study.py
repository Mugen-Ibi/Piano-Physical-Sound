
"""Held, staccato, accelerating repeated strikes and random chords, MAPS ENSTDkCl.

Only the two test-stimulus subsets selected by maps_notes are supported.
Preserve MIDI performance and timing, flag sync problems, never load the reserve waveforms.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import numpy as np
from scipy.signal import butter, sosfiltfilt

import field_study as fs
import maps_notes as maps

EXPECTED = dict(key='25799a3752df40e0d746c75bfe8e1a458871b8f539e4fea370a0bd12858e359d',
                random='ac75ace2eacc3ec25700b3431dfd7c7422cda2ef124bfda95d9239362f3668ee')


@dataclass
class Performance:
    group: str
    id: str
    style: str
    split: str
    notes: list       # attack time, release time, MIDI key, velocity
    pedal: list       # time, CC64
    hashes: dict

    @property
    def pressed(self):
        return any(v >= 64 for t, v in self.pedal)

    @property
    def stop(self):
        last = max(t[1] for t in self.notes)
        if not self.pressed:
            return last
        down = max(t for t, v in self.pedal if v >= 64)
        return max(last, min(t for t, v in self.pedal if t > down and v < 64))


def parse(data, *, timeline=False):
    """Narrow, checked parser for MAPS SMF0. The CLI reads the original file."""
    if (len(data) < 26 or data[:12] != b'MThd\x00\x00\x00\x06\x00\x00\x00\x01'
            or data[14:18] != b'MTrk' or int.from_bytes(data[18:22], 'big') != len(data)-22):
        raise ValueError('Unexpected MIDI format')
    ppq = int.from_bytes(data[12:14], 'big')
    if not 0 < ppq < 32768:
        raise ValueError('Unsupported resolution')
    i, tick, tempo = 22, 0, 0
    notes, controls, held = [], [], {}
    track = []
    end = False

    def number():
        nonlocal i
        v = 0
        for _ in range(4):
            if i == len(data):
                raise ValueError('Truncated MIDI length')
            x = data[i]
            i += 1
            v = (v << 7) | (x & 127)
            if x < 128:
                return v
        raise ValueError('Invalid MIDI length')

    while i < len(data):
        tick += number()
        if i+3 > len(data):
            raise ValueError('Truncated event')
        status, key, value = data[i:i+3]
        i += 3
        if status == 0xff:
            if (key, value) == (0x51, 3) and not tick and not tempo:
                tempo = int.from_bytes(data[i:i+3], 'big')
                i += 3
                continue
            if (key, value) == (0x2f, 0):
                end = True
                break
            raise ValueError('Unexpected meta event')
        if not tempo or not key < 128 or not value < 128:
            raise ValueError('Invalid time or data')
        seconds = tick * tempo / (1e6*ppq)
        if timeline:
            # Keep the exact order of simultaneous MIDI events. Match the
            # product's double-precision beat conversion for sample rounding.
            track.append((tick, status, key, value))
        if status == 0x90 and value:
            if not 21 <= key <= 108 or key in held:
                raise ValueError('Unexpected note')
            held[key] = (seconds, value)
        elif status in (0x80, 0x90):
            start, speed = held.pop(key)
            notes.append((start, seconds, key, speed))
        elif status == 0xb0 and key == 64:
            controls.append((seconds, value))
        else:
            raise ValueError('Unexpected channel event')
    if not end or held or i != len(data) or not notes:
        raise ValueError('Incomplete track')
    if timeline:
        from research.framework.native import Event
        from research.framework.render import frame_at
        def time(t):
            return (t / ppq) * 60 / (60000000. / tempo)
        events = []
        for t, status, key, value in track:
            frame = frame_at(time(t))
            if status == 0xb0:
                events.append(Event.cc(frame, key, value))
            elif status == 0x90 and value:
                events.append(Event.on(frame, key, value))
            else:
                events.append(Event.off(frame, key))
        return time(tick), events
    return sorted(notes), controls


def partition(keys):
    if len(set(keys)) == 1:
        return ('dev', 'check', 'reserve')[keys[0] % 3]
    name = ','.join(str(k) for k in sorted(keys))
    bucket = int.from_bytes(sha256(name.encode('ascii')).digest(), 'big') % 6
    return ('dev', 'check', 'reserve', 'reserve', 'reserve', 'reserve')[bucket]


def inventory(groups=('key', 'random')):
    for group in groups:
        if group not in EXPECTED:
            raise ValueError('Unknown source')
        s = (maps.ROOT/(group+'.json')).read_text(encoding='utf8')
        if sha256(s.encode()).hexdigest() != EXPECTED[group]:
            raise ValueError('Unrecognized archive manifest')
        hashes = json.loads(s)
        for name in sorted(hashes):
            if not name.endswith('.mid'):
                continue
            match = (maps.KEY if group == 'key' else maps.CHORD).fullmatch(name)
            if not match:
                raise ValueError(name)
            mid = maps.ROOT/group/name
            if fs.sha(mid) != hashes[name]:
                raise ValueError('Changed MIDI')
            notes, controls = parse(mid.read_bytes())
            style = match[1] if group == 'key' else 'P'+match[1]
            keys = [n[2] for n in notes]
            if group == 'key' and (set(keys) != {int(match[4])} or len(keys) != (15 if style == 'RE' else 1)):
                raise ValueError(name)
            if group == 'random' and (len(keys) != int(match[1]) or len(keys) != len(set(keys))):
                raise ValueError(name)
            recording = mid.with_suffix('.wav').name
            yield Performance(group, mid.stem, style, partition(keys), notes, controls,
                              dict(mid=hashes[name], wav=hashes[recording]))


def render(perf, exe, folder, options):
    mid = maps.ROOT/perf.group/(perf.id+'.mid')
    wav = folder/(perf.id+'.wav')
    subprocess.run([exe, 'render', mid, wav, *options], check=True, stdout=subprocess.DEVNULL)
    return wav


def slices(rate, samples, start, end):
    lo, hi = round(start*rate), round(end*rate)
    if lo < 0 or hi > len(samples) or lo >= hi:
        raise ValueError('Measurement interval exceeds the recording')
    return samples[lo:hi]


def power(x):
    return float(np.mean(x**2))


def analyze(path, perf):
    if perf.split not in ('dev', 'check'):
        raise ValueError('Reserved source')
    rate, raw = fs.read(path, seconds=9)
    return analyze_samples(rate, raw, perf)


def analyze_samples(rate, raw, perf):
    if perf.split not in ('dev', 'check'):
        raise ValueError('Reserved source')
    if raw.ndim != 2 or raw.shape[1] != 2 or not np.isfinite(raw).all():
        raise ValueError('Expected stereo samples')
    audio = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    start = perf.notes[0][0]
    duration = perf.stop-start
    # Measure pre-pedal room level. Do not undo key or pedal events.
    pre = power(slices(rate, audio, .11, .32))
    # Allow a single global onset offset. Preserve all within-performance timing.
    seek = start-.100
    z = slices(rate, audio, seek, start+.240)
    w = round(rate*.002)
    envelope = (z[:(len(z)//w)*w]**2).reshape(-1, w*2).mean(axis=1)
    above = np.flatnonzero(envelope > max(envelope.max()*.004, pre*10))
    offset = (seek+above[0]*w/rate-start) if len(above) else 0.
    origin = start+offset
    def block(a, b):
        return slices(rate, audio, origin+a, origin+b)
    def db(m):
        return float(fs.db(m))
    ref = power(block(.02, .160))
    if ref < 1.e-15:
        raise ValueError('Silent first blow')
    def level(a, b):
        return db(power(block(a, b))/ref)
    releases = [level(duration+a, duration+b) for a, b in
                ((.030, .120), (.150, .250), (.320, .450), (.600, .750), (.860, 1.010))]
    # Use the time scale of the fastest strikes in the final group.
    attacks, contrasts = [], []
    for on, off, key, velocity in perf.notes:
        t = on-start
        attacks.append(level(t+.005, t+.050))
        if t > .04:
            contrasts.append(attacks[-1]-level(t-.04, t-.005))
    spec, level_curve, width, high = [], [], [], []
    for t in np.arange(0., duration+.70, .05):
        x = block(t, t+.1)
        erb, bands, _ = fs.frame(x, rate)
        spec.append(np.maximum(-55., fs.db(erb)))
        q = power(x)
        level_curve.append(db(q/ref))
        width.append(db(power(.5*(x[:, 0]-x[:, 1])) / max(q, 1e-18)))
        high.append(db(bands[5:, :2].sum()))
    return dict(offset=float(offset), detected=bool(len(above)), early_dbfs=db(ref), noise=db(pre/ref),
                attack=level(0, .02), high=high[0], releases=releases, attacks=attacks, rise=contrasts,
                spectrum=spec, envelope=level_curve, side=width, air=high)


def compare(perf, ref, test):
    def difference(k):
        return np.asarray(test[k])-np.asarray(ref[k])
    def mad(x):
        return float(np.mean(abs(x)))
    def rnd(x):
        return round(float(x), 5)
    # Only the observed room level and the real signal determine eligibility.
    active = np.asarray(ref['envelope']) >= max(-35, ref['noise']+10)
    flags = []
    if not ref['detected'] or not test['detected']:
        flags.append('onset')
    if abs(ref['offset']) > .055 or abs(test['offset']) > .055:
        flags.append('offset')
    if ref['noise'] > -18:
        flags.append('low_snr')
    if not active.any():
        flags.append('inactive')
    scores = dict(attack=difference('attack'), high=difference('high'))
    for j, t in enumerate((30, 150, 320, 600, 860)):
        diff = difference('releases')[j]
        scores[f'off_{t}'] = diff
        if ref['releases'][j] >= ref['noise']+10:
            scores[f'clear_{t}'] = diff
    if active.any():
        for metric in ('spectrum', 'envelope', 'air', 'side'):
            scores[metric+'_mae'] = mad(difference(metric)[active])
    if perf.style == 'RE':
        scores['rise_mae'] = mad(difference('rise'))
        scores['late_rise'] = np.mean(difference('rise')[-5:])
        scores['strike_mae'] = mad(difference('attacks')[1:])
    return dict(id=perf.id, style=perf.style, pedal=perf.pressed,
                keys=[note[2] for note in perf.notes], velocities=[note[3] for note in perf.notes],
                midi=perf.hashes['mid'], real=perf.hashes['wav'], flags=flags,
                early_dbfs=[rnd(row['early_dbfs']) for row in (ref, test)],
                offsets_ms=[rnd(row['offset']*1000) for row in (ref, test)],
                noise=rnd(ref['noise']), active_frames=int(active.sum()),
                reference_release=[rnd(x) for x in ref['releases']],
                candidate_release=[rnd(x) for x in test['releases']],
                delta={k: rnd(v) for k, v in scores.items()})


def summary(rows):
    grouped = defaultdict(list)
    for r in rows:
        name = 'chord' if len(r['style']) == 2 and r['style'][0] == 'P' else r['style']
        grouped[name].append(r)
        grouped[name+('-down' if r['pedal'] else '-up')].append(r)
    out = {}
    for name, group in grouped.items():
        valid = [r for r in group if not r['flags']]
        out[name] = dict(n=len(group), flagged=len(group)-len(valid), all=fs.summary(group),
                         unflagged=fs.summary(valid))
    return out


def run(exe, split, folder, workers=3, groups=('key', 'random'), options=(), style=None, *, memory=None):
    if split not in ('dev', 'check'):
        raise ValueError('Unknown or reserved split')
    if memory is not None:
        memory.check(exe, options)
    exe = exe.resolve(strict=True)
    folder = folder.resolve()
    if not folder.is_relative_to(fs.ROOT):
        raise ValueError('Use a new folder in the project')
    performances = [p for p in inventory(groups) if p.split == split and (not style or p.style == style)]
    if not performances or len(set(groups)) != len(groups):
        raise ValueError('Empty or duplicated selection')
    folder.mkdir(exist_ok=False, parents=True)

    def one(perf):
        path = maps.ROOT/perf.group/(perf.id+'.wav')
        if fs.sha(path) != perf.hashes['wav']:
            raise ValueError(f'Changed reference: {path}')
        if memory is not None:
            midi = (maps.ROOT/perf.group/(perf.id+'.mid')).read_bytes()
            if sha256(midi).hexdigest() != perf.hashes['mid']:
                raise ValueError('Changed performance')
            digest, raw = memory.performance(*parse(midi, timeline=True))
            rate = memory.descriptor['rate']
            row = compare(perf, analyze(path, perf), analyze_samples(rate, raw[:9*rate], perf))
            row['synth'] = digest
            return row
        file = render(perf, exe, folder, options)
        row = compare(perf, analyze(path, perf), analyze(file, perf))
        row['synth'] = fs.sha(file)
        return row
    rows = []
    with ThreadPoolExecutor(workers) as pool:
        for n, entry in enumerate(pool.map(one, performances)):
            rows.append(entry)
            if (n+1) % 40 == 0:
                print(f'{n+1}/{len(performances)}', flush=True)
    out = dict(version=1, split=split, options=options, engine=fs.sha(exe), style=style,
               groups=groups, summary=summary(rows), rows=rows)
    if memory is not None:
        out['render'] = memory.descriptor
    with (folder/'results.json').open('x', encoding='utf8') as stream:
        json.dump(out, stream, indent=1, ensure_ascii=False, allow_nan=False)
        stream.write('\n')
    for style, row in out['summary'].items():
        print(style, row['n'], 'flags', row['flagged'],
              ' '.join(f"{k}={v['mae']:.2f}" for k, v in row['all'].items()
                       if k in ('envelope_mae', 'spectrum_mae', 'off_320', 'clear_320', 'rise_mae', 'strike_mae')))
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('split', choices=['dev', 'check'])
    parser.add_argument('folder', type=Path)
    parser.add_argument('--groups', choices=list(EXPECTED), nargs='+', default=list(EXPECTED))
    parser.add_argument('--style', choices=['NO', 'ST', 'RE']+[f'P{i}' for i in range(2, 8)])
    parser.add_argument('--workers', type=int, default=3, choices=range(1, 9))
    args = parser.parse_args()
    run(args.exe, args.split, args.folder, args.workers, args.groups, style=args.style)
