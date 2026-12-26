"""R23. Stereo spectral evolution of the wound courses. Offline analyses only.

Compare matched field_study and maps_study outputs. Keep MAPS single and
repeated first strokes separate. Repeat windows use the first 320 ms of
the aligned first note. No reserve or final-test splits are supported.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path

import numpy as np
from scipy.fft import rfft
from scipy.signal import butter, find_peaks, sosfiltfilt

import acoustics
import field_study as field
import maps_notes
import maps_study as maps

EDGES = (1000, 2000, 3000, 4000, 6000, 8000)
WINDOWS = [(i, i+160) for i in range(40, 781, 80)]
REPEAT = [(40, 200), (200, 320)]
NOISE = (-93, -23)
SEED = 233567
DRAWS = 4096


def spectrum(rate, y):
    """Total 20 Hz–16 kHz, per-band level and concentration. Stereo power."""
    if (not 32000 <= rate <= 192000 or y.ndim != 2 or y.shape[1] != 2
            or not 16 <= len(y) <= rate//2 or not np.isfinite(y).all()):
        raise ValueError('Invalid stereo frame')
    size = rate//2
    w = np.hanning(len(y))
    p = np.sum(abs(rfft(y.T*w, n=size))**2, axis=0)/(size*(w@w))
    lo, hi, *bins = np.searchsorted(np.fft.rfftfreq(size, 1/rate), (20, 16000, *EDGES))
    levels, concentration = [], []
    for a, b in zip(bins, bins[1:]):
        z = p[a:b]
        power = z.sum()
        levels.append(power)
        concentration.append((z@z)*len(z)/max(power**2, 1.e-60))
    return p[lo:hi].sum(), np.asarray(levels), field.db(np.maximum(1., concentration))


def cue(rate, first, pre):
    """Sensitivity of the original 2 kHz boundary to line location."""
    def power(y):
        w = np.hanning(len(y))
        return np.sum(abs(rfft(y.T*w, n=rate))**2, axis=0)/(rate*(w@w))
    p = power(first)
    ix = find_peaks(p[1900:3000], distance=10)[0]+1900
    strongest = ix[np.argsort(-p[ix])[:8]]
    return dict(peaks_hz=strongest.tolist(), levels={str(h): round(float(field.db(
        p[h:3000].sum()/p[20:16000].sum())), 5) for h in (1900, 1950, 2000, 2050, 2100, 2200, 2300)},
        earlier_background=None if len(pre) < .1*rate else
        round(float(field.db(power(pre)[2000:3000].sum()/p[20:16000].sum())), 5))


def measure(rate, y, origin, key, repeated=False):
    if not np.isfinite(origin) or origin < 0 or not 21 <= key <= 40:
        raise ValueError('Invalid origin or register')
    if (not 32000 <= rate <= 192000 or y.ndim != 2 or y.shape[1] != 2
            or not np.isfinite(y).all()):
        raise ValueError('Expected a finite stereo recording')
    start = round(origin*rate)
    windows = REPEAT if repeated else WINDOWS
    if start + round(windows[-1][1]*rate/1000) > len(y):
        raise ValueError('Truncated signal')
    y = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), y, axis=0)

    def frame(t):
        a, b = (max(0, start+round(ms*rate/1000)) for ms in t)
        return y[a:b]

    total, bands, concentration = zip(*(spectrum(rate, frame(w)) for w in windows))
    if total[0] < 1.e-18:
        raise ValueError('Silent reference frame')
    noise = frame(NOISE)
    noise_db = None
    if len(noise) >= .05*rate:
        noise_db = field.db(spectrum(rate, noise)[1]/total[0]).round(5).tolist()
    a, b, count = acoustics.estimate_partials(frame((0, 320 if repeated else 1200)),
                                              rate, 440*2**((key-69)/12))
    detail = dict(cue=cue(rate, frame(windows[0]), frame((-150, -30)))) if key == 24 else {}
    return dict(onset=origin, rate=rate, background=noise_db, peaks=count, **detail,
                f1=None if a is None else round(float(a), 5),
                B_micro=None if b is None else round(float(b)*1e6, 5),
                level=field.db(np.array(bands)/total[0]).round(5).tolist(),
                concentration=np.array(concentration).round(5).tolist())


def score(errors, keys):
    """Keep all repeated observations of one key together when resampling."""
    if not len(errors):
        return {'n': 0}
    z = np.array(errors)
    keys, idx = np.unique(keys, return_inverse=True)
    changes = np.abs(z[:, 1])-np.abs(z[:, 0])
    sums = np.bincount(idx, weights=changes)
    counts = np.bincount(idx)
    rng = np.random.default_rng(SEED)
    pick = rng.integers(len(keys), size=(DRAWS, len(keys)))
    diff = sums[pick].sum(axis=1)/counts[pick].sum(axis=1)
    return dict(n=len(z), keys=len(keys), mae=np.mean(abs(z), 0).round(5).tolist(),
                bias=z.mean(0).round(5).tolist(), change=round(float(changes.mean()), 5),
                ci95=np.quantile(diff, [.025, .975]).round(5).tolist() if len(keys) > 1 else None)


def summary(rows, gate):
    """Equal weight per accepted note-band-window cell. Gate the reference only."""
    errors = defaultdict(list)
    keys = defaultdict(list)
    for r in rows:
        vals = [r[k] for k in ('real', 'old', 'new')]
        levels = np.array([a['level'] for a in vals])
        conc = np.array([a['concentration'] for a in vals])
        noise = vals[0]['background']
        if gate is not None:
            if noise is None:
                continue
            valid = levels[0] > np.array(noise)+gate
            valid &= valid[:1].copy()
        else:
            valid = np.ones_like(levels[0], dtype=bool)
        diff = levels[1:]-levels[:1]
        decay = diff-diff[:, :1]
        stats = {'initial': (diff[:, :1], valid[:1]),
                 'level': (diff[:, 1:], valid[1:]),
                 'decay': (decay[:, 1:], valid[1:]),
                 'decay_first': (decay[:, 1:4], valid[1:4]),
                 'concentration': (conc[1:]-conc[:1], valid)}
        if len(valid) >= 5:
            curve = diff[:, 2]-(diff[:, 0]+diff[:, 4])*.5
            stats.update(decay_late=(decay[:, 4:], valid[4:]),
                         dip=(curve[:, None, :], (valid[2] & valid[4])[None, :]))
        for band, sel in [('2-3', [1]), ('3-4', [2]), ('4-6', [3]), ('6-8', [4]),
                          ('2-8', [1, 2, 3, 4])]:
            for metric, (value, allowed) in stats.items():
                z = value[:, :, sel][:, allowed[:, sel]].T
                index = (band, metric)
                errors[index].extend(z)
                keys[index].extend([r['key']]*len(z))
    result = {}
    for index in errors:
        band, metric = index
        result.setdefault(band, {})[metric] = score(errors[index], keys[index])
    return result


def cases(split):
    if split not in ('dev', 'check'):
        raise ValueError('Only pilot splits are supported')
    for label, key, vel, path, digest in field.entries(split):
        if key <= 40:
            yield label, key, vel, path, digest, None
    for perf in maps.inventory(['key']):
        t, release, key, vel = perf.notes[0]
        if perf.style not in ('NO', 'RE') or perf.split != split or key > 40:
            continue
        if release-t < (.32 if perf.style == 'RE' else .94):
            raise ValueError('Window exceeds first MIDI note')
        yield perf.style, key, vel, maps_notes.ROOT/'key'/(perf.id+'.wav'), perf.hashes['wav'], perf


def evaluate(split, folders):
    if split not in ('dev', 'check'):
        raise ValueError('Expected dev or check')
    reports = []
    for f, m in folders:
        a = json.loads((f/'field.json').read_bytes())
        b = json.loads((m/'results.json').read_bytes())
        if (a['split'] != split or b['split'] != split or a['engine'] != b['engine']
                or a['options'] or b['options'] or a['version'] != 1 or b['version'] != 1):
            raise ValueError('Incompatible reports or settings')
        field_rows = {(r['instrument'], r['key'], r['velocity']): r for r in a['rows']}
        maps_rows = {r['id']: r for r in b['rows']}
        if len(field_rows) != len(a['rows']) or len(maps_rows) != len(b['rows']):
            raise ValueError('Duplicate takes')
        reports.append((f, m, a['engine'], field_rows, maps_rows))
    if len(reports) != 2:
        raise ValueError('Two engines required')
    rows, groups = [], defaultdict(list)
    for label, key, vel, source, digest, perf in cases(split):
        checksum = field.sha(source)
        if digest and checksum != digest:
            raise ValueError('Changed reference')
        row = dict(instrument=label, key=key, velocity=vel, source=checksum)
        if perf:
            row.update(midi=perf.hashes['mid'], pedal=perf.pressed, id=perf.id,
                       hold_ms=round((perf.notes[0][1]-perf.notes[0][0])*1000, 5))
        for tag, (f, m, engine, fr, mr) in zip(('old', 'new'), reports):
            if perf:
                r = mr[perf.id]
                if r['real'] != checksum or r['midi'] != perf.hashes['mid']:
                    raise ValueError('Mismatched MAPS reference')
                synth = m/source.name
                onset, sim = (perf.notes[0][0]+t*.001 for t in r['offsets_ms'])
                row[tag+'_flags'] = r['flags']
                row[tag+'_offsets_ms'] = r['offsets_ms']
            else:
                r = fr[label, key, vel]
                if r['source'] != checksum:
                    raise ValueError('Mismatched field reference')
                synth = f/f'{key}-{vel}.wav'
                onset, sim = r['ref_onset'], r['synth_onset']
            if field.sha(synth) != r['synth']:
                raise ValueError('Changed render')
            if tag == 'old':
                row['real'] = measure(*field.read(source), onset, key, label == 'RE')
            elif onset != row['real']['onset']:
                raise ValueError('Changed alignment')
            row[tag] = measure(*field.read(synth), sim, key, label == 'RE')
            row[tag+'_sha'] = r['synth']
        rows.append(row)
        groups[label].append(row)
    out = {}
    for label, subset in groups.items():
        out[label] = dict(n=len(subset), all=summary(subset, None), snr10=summary(subset, 10),
                          snr20=summary(subset, 20).get('2-8', {}))
        for name, part in [('single', [r for r in subset if r['key'] < 29]),
                           ('pair', [r for r in subset if r['key'] >= 29])]:
            out[label][name] = summary(part, 10).get('2-8', {})
    return dict(split=split, engines=[r[2] for r in reports], edges_hz=EDGES,
                windows_ms=WINDOWS, repeat_ms=REPEAT, noise_ms=NOISE, draws=DRAWS,
                seed=SEED, summary=out, rows=rows)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('split', choices=('dev', 'check'))
    p.add_argument('old_field', type=Path)
    p.add_argument('old_maps', type=Path)
    p.add_argument('new_field', type=Path)
    p.add_argument('new_maps', type=Path)
    p.add_argument('output', type=Path)
    args = p.parse_args()
    result = evaluate(args.split, [(args.old_field, args.old_maps), (args.new_field, args.new_maps)])
    with args.output.open('x', encoding='utf-8') as file:
        json.dump(result, file, allow_nan=False, separators=(',', ':'))
        file.write('\n')
