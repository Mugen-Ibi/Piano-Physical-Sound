"""R14. Stereo spectra and changes between dynamics of the same key.

Requires the local recordings described in docs/rd07/plan.md and maps.md.
MAPS NO is restricted to the dev run. Check uses only Plath, Iowa and C5.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

import field_study as fs
import maps_study as ms

ROLES = {32: 'P', 76: 'M', 102: 'F', 116: 'F'}


@dataclass
class Note:
    name: str
    key: int
    velocity: int
    role: str
    path: Path
    digest: str
    perf: ms.Performance | None = None


def dev_maps():
    # Select on the manifest name *before* opening any MIDI or audio.
    manifest = (ms.maps.ROOT/'key.json').read_text(encoding='utf8')
    if sha256(manifest.encode()).hexdigest() != ms.EXPECTED['key']:
        raise ValueError('Unknown MAPS manifest')
    hashes = json.loads(manifest)
    for name in sorted(hashes):
        match = ms.maps.KEY.fullmatch(name)
        if not match or match[1] != 'NO' or match[5] != 'mid':
            continue
        key = int(match[4])
        if ms.partition([key]) != 'dev':
            continue
        path = ms.maps.ROOT/'key'/name
        if fs.sha(path) != hashes[name]:
            raise ValueError('Changed dev MIDI')
        notes, controls = ms.parse(path.read_bytes())
        if len(notes) != 1 or notes[0][2] != key:
            raise ValueError('Unexpected dev note')
        wav = path.with_suffix('.wav')
        perf = ms.Performance('key', path.stem, 'NO', 'dev', notes, controls,
                              dict(mid=hashes[name], wav=hashes[wav.name]))
        yield Note('MAPS', key, notes[0][3], match[2], wav, hashes[wav.name], perf)


def entries(split):
    if split not in ('dev', 'check'):
        raise ValueError('Unknown split')
    for name, key, v, path, expected in fs.entries(split):
        yield Note(name, key, v, ROLES[v], path, expected or fs.sha(path))
    if split == 'dev':
        maps = list(dev_maps())
        if len(maps) != 90 or len({(n.key, n.role) for n in maps}) != 90:
            raise ValueError('Expected three NO dynamics at each of 30 development keys')
        yield from maps


def spectrum(block, rate):
    fine, field, center = fs.frame(block, rate)
    p = field[:, :2].sum(axis=1)
    # Absolute Hann-weighted band levels for SNR. The same gain applies to both channels.
    w = np.hanning(len(block))
    hz = np.fft.rfftfreq(len(block), 1/rate)
    bins = np.sum(abs(np.fft.rfft(block.T*w))**2, axis=0)
    total = np.sum(bins[(hz >= 20) & (hz < 16000)])/(len(block)*np.dot(w, w))
    return p, np.maximum(-55., fs.db(fine)), np.log2(center), total


def map_onset(x, rate, start):
    pre = ms.power(ms.slices(rate, x, .11, .32))
    seek = start-.100
    y = ms.slices(rate, x, seek, start+.240)
    n = round(rate*.002)
    env = (y[:(len(y)//n)*n]**2).reshape(-1, n*2).mean(axis=1)
    above = np.flatnonzero(env > max(env.max()*.004, pre*10))
    offset = (seek+above[0]*n/rate-start) if len(above) else 0.
    return round((start+offset)*rate), bool(len(above) and abs(offset) <= .055)


def features(rate, raw, start=None):
    if (not 32000 <= rate <= 192000 or raw.ndim != 2 or raw.shape[1] != 2 or len(raw) < .2*rate or
            not np.isfinite(raw).all() or np.max(abs(raw)) < 1e-8):
        raise ValueError('Invalid stereo input')
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    if start is not None:
        onset, ok = map_onset(x, rate, start)
    else:
        onset, ok = int(np.argmax(abs(x).max(axis=1) >= .12*abs(x).max())), True
    def window(a, b):
        i, j = onset + round(a*rate/1000), onset + round(b*rate/1000)
        if not 0 <= i < j <= len(x):
            raise ValueError('Window unavailable')
        return x[i:j]
    onset_block = window(0, 20)
    body = window(20, 200)
    p, erb, center, total = spectrum(body, rate)
    attack, attack_erb, _, _ = spectrum(onset_block, rate)
    first, _, _, _ = spectrum(window(0, 100), rate)
    margins = {}
    if onset >= round(.10*rate):
        floor, _, _, noise = spectrum(window(-100, -30), rate)
        for i in (5, 6):
            margins[i] = fs.db(total*p[i:].sum()) - fs.db(noise*floor[i:].sum())
    desc = dict(level=fs.db(ms.power(body)), onset=fs.db(ms.power(onset_block)/ms.power(body)),
                high2=fs.db(p[5:].sum()), high4=fs.db(p[6:].sum()), mid=fs.db(p[4]),
                low_high=fs.db(p[5]), upper=fs.db(p[6]), air=fs.db(p[7]), center=center,
                attack2=fs.db(attack[5:].sum()), attack4=fs.db(attack[6:].sum()),
                first2=fs.db(first[5:].sum()), first4=fs.db(first[6:].sum()),
                erb=erb, attack_erb=attack_erb)
    return desc, [bool(ok and margins.get(i, -1) >= 10) for i in (5, 6)]


def difference(a, b):
    return {k: a[k]-b[k] for k in a}


def stats(rows):
    table = defaultdict(list)
    for r in rows:
        for k, value in r.items():
            table[k].append(value)
    return {k: [round(float(np.mean(np.abs(v))), 6), round(float(np.mean(v)), 6), len(v)]
            for k, v in table.items()}


def compare(rows):
    # Rows contain (Note, reference, candidate, reference eligibility). Always keep the raw comparison.
    units, by_key = defaultdict(list), defaultdict(dict)
    for note, ref, test, eligible in rows:
        if note.role in by_key[note.key]:
            raise ValueError('Duplicated key/dynamic')
        by_key[note.key][note.role] = (note, ref, test, eligible)
        d = difference(test, ref)
        for ok, k in zip(eligible, ('high2', 'high4')):
            if ok:
                d[k+'_snr'] = d[k]
        units['all'].append(d)
        units[note.role].append(d)
    for group in by_key.values():
        for pair in ('PM', 'MF', 'PF'):
            if not all(s in group for s in pair):
                continue
            (a, ar, at, au), (b, br, bt, bu) = [group[s] for s in pair]
            if a.velocity >= b.velocity:
                raise ValueError('Unexpected velocity order')
            ref, test = difference(br, ar), difference(bt, at)
            d = difference(test, ref)
            same = a.perf is None or a.perf.pressed == b.perf.pressed
            if same and ref['level'] >= 6 and test['level'] <= 0:
                raise ValueError('Nonpositive synthetic span')
            for i, k in enumerate(('high2', 'high4')):
                if au[i] and bu[i]:
                    d[k+'_snr'] = d[k]
                    if same:
                        d[k+'_matched'] = d[k]
                if same and ref['level'] >= 6:
                    slope = 10*(test[k]/test['level'] - ref[k]/ref['level'])
                    d[k+'_per10'] = slope
                    if au[i] and bu[i]:
                        d[k+'_per10_snr'] = slope
            units[pair].append(d)
    return {k: stats(v) for k, v in units.items()}


def summarize(rows):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row[0].name].append(row)
    return {name: compare(group) for name, group in grouped.items()}


def run(exe, split, directory, workers):
    notes = list(entries(split))
    exe, directory = exe.resolve(strict=True), directory.resolve()
    if not directory.is_relative_to(fs.ROOT):
        raise ValueError('Use a new directory in the project')
    directory.mkdir(parents=True, exist_ok=False)
    def render(note):
        if note.perf:
            return ms.render(note.perf, exe, directory, ())
        return fs.render(exe, directory, note.key, note.velocity)
    todo = {((n.perf.id,) if n.perf else (n.key, n.velocity)): n for n in notes}
    def measure(note):
        if fs.sha(note.path) != note.digest:
            raise ValueError('Changed reference')
        key = (note.perf.id,) if note.perf else (note.key, note.velocity)
        test = outputs[key]
        start = note.perf.notes[0][0] if note.perf else None
        ref, mask = features(*fs.read(note.path, seconds=9), start)
        result, _ = features(*fs.read(test, seconds=9), start)
        source = dict(name=note.name, key=note.key, v=note.velocity, role=note.role,
                      mask=mask, ref=note.digest, test=fs.sha(test))
        if note.perf:
            source.update(midi=note.perf.hashes['mid'], pedal=note.perf.pressed)
        return (note, ref, result, mask), source
    with ThreadPoolExecutor(workers) as pool:
        outputs = dict(zip(todo, pool.map(render, todo.values()), strict=True))
        rows, sources = zip(*pool.map(measure, notes))
    report = dict(split=split, engine=fs.sha(exe), sources=sources, summary=summarize(rows))
    (directory/'report.json').write_text(json.dumps(report, allow_nan=False, indent=1)+'\n', encoding='utf8')
    for name, group in report['summary'].items():
        print(name, group['all']['high4'], group.get('PF', {}).get('high4'))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('exe', type=Path)
    p.add_argument('split', choices=('dev', 'check'))
    p.add_argument('directory', type=Path)
    p.add_argument('--workers', type=int, default=3, choices=range(1, 4))
    args = p.parse_args()
    run(args.exe, args.split, args.directory, args.workers)
