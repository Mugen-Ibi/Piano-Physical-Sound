"""R26. Measure motion below the first partial on held notes from MIDI 57.

Use the original time origins and hashes from field_study and maps_study.
Bands can overlap. They do not identify a particular radiating surface.
"""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json

import numpy as np
from scipy.signal import butter, sosfiltfilt, find_peaks
from scipy.signal.windows import blackmanharris

import field_study as fs
import maps_study as ms

WINDOWS = ((0, 100), (110, 260), (260, 410), (410, 610), (610, 1110), (1110, 1610), (110, 1110))
EDGES = ((40, 80), (80, 115), (115, 160), (40, 160))
HERTZ = np.arange(40, 160)


def pressure(y, rate):
    """Mean stereo power per one Hz bin. Resolution still depends on duration."""
    if y.ndim != 2 or y.shape[1] != 2 or not .05*rate <= len(y) <= rate:
        raise ValueError('Invalid time or channel count')
    win = blackmanharris(len(y), sym=False)
    z = np.fft.rfft(y*win[:, None], n=rate, axis=0)[40:160]
    bins = (abs(z)**2).sum(axis=1)/(rate*(win@win))
    return bins, np.stack([bins[(HERTZ >= lo) & (HERTZ < hi)].sum() for lo, hi in EDGES])


def measure(rate, y, at, maps=False):
    if not 32000 <= rate <= 192000 or not np.isfinite(y).all() or not np.isfinite(at):
        raise ValueError('Not a finite waveform and onset')
    x = sosfiltfilt(butter(3, 20, fs=rate, btype='highpass', output='sos'), y, axis=0)
    section = lambda a, b: ms.slices(rate, x, at+a/1000, at+b/1000)
    scale = np.mean(section(20, 160)**2)
    if scale < 1.e-15:
        raise ValueError('Silent')
    values = [pressure(section(a, b), rate) for a, b in WINDOWS]
    data = fs.db(np.stack([bands for _, bands in values])/scale)
    noise = None
    if maps:
        bg = ms.slices(rate, x, .11, .32)
    elif at >= .080:
        bg = section(-80, -20)
    else:
        bg = None
    if bg is not None:
        noise = fs.db(pressure(bg, rate)[1]/scale).round(5).tolist()
    return dict(bands=data.round(5).tolist(), spectrum=fs.db(values[-1][0]/scale).round(5).tolist(),
                noise=noise, level=round(float(fs.db(scale)), 5))


def row_data(spec):
    info, first, second = spec
    if fs.sha(first) != info['source'] or fs.sha(second) != info['synth']:
        raise ValueError('Changed recording or synthesis')
    left, right = [measure(*fs.read(p), t, info['instrument']=='MAPS')
                   for p, t in zip((first, second), info['times'], strict=True)]
    return dict(**info, real=left, model=right)


def series(field, maps):
    ref = json.loads((field/'field.json').read_bytes())
    split = ref['split']
    if split not in ('dev', 'check', 'b1') or ref['version'] != 1:
        raise ValueError('Expected a released cohort')
    for r, (inst, k, v, p, expected) in zip(ref['rows'], fs.entries(split), strict=True):
        if (r['instrument'], r['key'], r['velocity']) != (inst, k, v) or (expected and r['source'] != expected):
            raise ValueError('Mismatched strike')
        if k >= 57:
            yield dict(instrument=inst, key=k, velocity=v, pedal=False, source=r['source'], synth=r['synth'],
                       flags=[], times=[r['ref_onset'], r['synth_onset']]), p, field/f'{k}-{v}.wav'
    if maps is None:
        return
    data = json.loads((maps/'results.json').read_bytes())
    if (data['version'] != 1 or split not in ('dev','check') or data['split'] != split
            or data['engine'] != ref['engine'] or data['options'] != ref['options']):
        raise ValueError('Incompatible split or engine')
    notes = {p.id:p for p in ms.inventory(['key']) if p.split == split and p.style == 'NO' and p.notes[0][2] >= 57}
    seen = set()
    for r in data['rows']:
        if r['id'] not in notes:
            continue
        p = notes[r['id']]
        if r['id'] in seen or r['midi'] != p.hashes['mid'] or r['real'] != p.hashes['wav']:
            raise ValueError('Mismatched MAPS strike')
        seen.add(r['id'])
        a, b, k, v = p.notes[0]
        if b-a < 1.65:
            raise ValueError('Short key hold')
        src = ms.maps.ROOT/'key'/(p.id+'.wav')
        yield dict(instrument='MAPS', key=k, velocity=v, pedal=p.pressed, source=r['real'], synth=r['synth'],
                   flags=r['flags'], times=[a+z/1000 for z in r['offsets_ms']]), src, maps/(p.id+'.wav')
    if seen != set(notes):
        raise ValueError('Incomplete held notes')


def summarize(rows):
    by = defaultdict(list)
    for r in rows:
        source = r['instrument']
        if source == 'MAPS':
            source += '-wet' if r['pedal'] else '-dry'
        by[source].append(r)
    summaries = {}
    for instrument, cases in by.items():
        pair = np.array([[r[t]['bands'] for t in ('real', 'model')] for r in cases])
        qualified = np.zeros_like(pair[:, 0], dtype=bool)
        for i, r in enumerate(cases):
            if r['real']['noise'] and not r['flags']:
                qualified[i] = (pair[i, 0] >= np.array(r['real']['noise'])+10) & (pair[i, 0] >= -55)
        groups = {}
        for name, keep in [('all', np.ones_like(qualified)), ('clean', qualified)]:
            windows = {}
            for j, (a, b) in enumerate(WINDOWS):
                values = []
                for col in range(len(EDGES)):
                    x = pair[keep[:, j, col], :, j, col]
                    if not x.size:
                        values.append(None)
                    else:
                        diff = x[:, 1]-x[:, 0]
                        values.append(dict(n=len(x), mean=x.mean(axis=0).round(4).tolist(),
                                           mae=round(float(np.mean(abs(diff))), 4),
                                           bias=round(float(np.mean(diff)), 4)))
                windows[f'{a}-{b}'] = values
            records = [r for i, r in enumerate(cases) if keep[i, -1, -1]]
            spectra = {}
            for tag in ('real', 'model'):
                if not records:
                    continue
                db = np.array([r[tag]['spectrum'] for r in records])
                median = np.median(db, axis=0)
                ids, _ = find_peaks(median, prominence=1, distance=5)
                ix = ids[np.argsort(-median[ids])]
                spectra[tag] = dict(median=median.round(4).tolist(), peaks=HERTZ[ix[:6]].tolist())
            groups[name] = dict(windows=windows, spectrum=spectra)
        summaries[instrument] = groups
    return summaries


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('field', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--maps', type=Path)
    parser.add_argument('--workers', type=int, default=2, choices=(1, 2, 3))
    args = parser.parse_args()
    with ThreadPoolExecutor(args.workers) as pool:
        cases = list(pool.map(row_data, series(args.field, args.maps)))
    data = json.loads((args.field/'field.json').read_bytes())
    report = dict(version=1, engine=data['engine'], split=data['split'], windows=WINDOWS, bands=EDGES,
                  options=data['options'], results=summarize(cases), rows=cases)
    with args.out.open('x', encoding='utf8') as stream:
        json.dump(report, stream, allow_nan=False, separators=(',', ':'))
        stream.write('\n')
    for source, records in report['results'].items():
        for name, group in records.items():
            last = group['windows']['110-1110'][-1]
            if last:
                print(source, name, last, *[g['peaks'] for g in group['spectrum'].values()])
