"""R27. Pressure diagnostics of isolated and repeated notes. No score edits.

A previous MAPS report is the allowlist, including its split, key and hashes.
Neither inventory traversal nor access to a reserved recording is necessary.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import subprocess

import numpy as np
from scipy.signal import butter, sosfiltfilt

import field_study as fs
import maps_study as ms

STYLES = ('RE', 'NO', 'ST')
WINDOWS = {'before': (-100, -60), 'pre': (-52, -12), 'attack': (5, 37), 'body': (40, 168), 'held': (170, 298),
           'gap': (370, 498), 'late': (850, 978), 'end': (1450, 1578), 'after': (2070, 2198)}
LINES = (1327, 1489, 1578, 1678, 1778, 2111, 2457, 3041)
BANDS = {'frame': (1200, 3200), 'upper': (3200, 6400), 'air': (6400, 12000),
         'rail': (350, 1200), 'low': (40, 350)}
RANGES = {'early': (1, 3), 'middle': (3, 10), 'fast': (10, 15)}


def allowed(row, split):
    """Check the name, split and MIDI key *before* opening any stimulus file."""
    if split not in ('dev', 'check') or row['style'] not in STYLES:
        raise ValueError('Only known key tests are supported')
    m = ms.maps.KEY.fullmatch(row['id']+'.mid')
    if (not m or m[1] != row['style'] or not 21 <= int(m[4]) <= 108 or
            row['keys'] != [int(m[4])] * (15 if m[1] == 'RE' else 1) or
            ms.partition(row['keys']) != split):
        raise ValueError('Invalid name or key for this split')


def performance(row, split):
    allowed(row, split)
    path = ms.maps.ROOT/'key'/(row['id']+'.mid')
    if fs.sha(path) != row['midi']:
        raise ValueError('Changed MIDI file')
    notes, pedal = ms.parse(path.read_bytes())
    if [n[2] for n in notes] != row['keys'] or [n[3] for n in notes] != row['velocities'] or len(set(row['velocities'])) != 1:
        raise ValueError('Wrong key or inconsistent velocity')
    return ms.Performance('key', row['id'], row['style'], split, notes, pedal, dict(mid=row['midi'], wav=row['real']))


def manifest(folder, split, styles=STYLES):
    data = json.loads((folder/'results.json').read_text(encoding='utf8'))
    if data['split'] != split or data['options'] or split not in ('dev', 'check'):
        raise ValueError('Wrong split or nonstandard rendering')
    rows = [r for r in data['rows'] if r['style'] in styles]
    if not rows or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Missing or duplicated entries')
    for row in rows:
        allowed(row, split)
    return rows


def save(path, data):
    with path.open('x', encoding='utf8', newline='\n') as f:
        json.dump(data, f, indent=1, ensure_ascii=False, allow_nan=False)
        f.write('\n')


def render(exe, source, split, dest, styles=STYLES, workers=2, log=False):
    rows = manifest(source, split, styles)
    exe = exe.resolve(strict=True)
    dest = dest.resolve()
    if not dest.is_relative_to(fs.ROOT) or workers not in (1, 2):
        raise ValueError('Use a local project folder and one or two workers')
    dest.mkdir(parents=True)
    def one(row):
        p = performance(row, split)
        ref = ms.maps.ROOT/'key'/(p.id+'.wav')
        if fs.sha(ref) != p.hashes['wav']:
            raise ValueError('Changed reference')
        out = dest/ref.name
        result = subprocess.run([exe, 'render', ref.with_suffix('.mid'), out], cwd=fs.ROOT, check=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        digest = fs.sha(out)
        if log:
            if digest != row['synth']:
                raise ValueError('Instrumentation changed the audio')
            return dict(id=p.id, synth=digest, events=contact(result.stderr, p.notes))
        entry = ms.compare(p, ms.analyze(ref, p), ms.analyze(out, p))
        entry['synth'] = digest
        return entry
    with ThreadPoolExecutor(workers) as pool:
        entries = list(pool.map(one, rows))
    record = dict(version=1, split=split, engine=fs.sha(exe), baseline=fs.sha(source/'results.json'), rows=entries, options=[])
    if log:
        record['summary'] = contacts_summary(entries)
        save(dest/'contact.json', record)
    else:
        record['summary'] = ms.summary(entries)
        save(dest/'results.json', record)


def contact(text, notes):
    """Analyze the instrumented engine's contact history at the CLI rate."""
    blocks = text.split('note ')[1:]
    if len(blocks) != len(notes):
        raise ValueError('Missing strikes')
    events = []
    for i, item in enumerate(blocks):
        rows = item.strip().splitlines()
        key, velocity, speed, mass = map(float, rows[0].split())
        t, f, u, h = np.array([list(map(float, row.split()[1:])) for row in rows[1:]]).T
        if (not np.array_equal(t, np.arange(len(t))) or (key, velocity) != notes[i][2:] or
                not np.isfinite([t, f, u, h]).all() or np.any(f < 0) or min(mass, speed) <= 0 or
                not np.isfinite([speed, mass]).all()):
            raise ValueError('Invalid integration history')
        impulse = f.sum()/48000
        if not np.isclose(impulse, mass*(speed-u[-1]), rtol=1e-4, atol=1e-8):
            raise ValueError('Momentum balance')
        positive = t[f > 0]
        events.append(dict(key=int(key), velocity=int(velocity), speed=speed, mass=mass,
                           first_ms=positive[0]/48 if len(positive) else None,
                           last_ms=positive[-1]/48 if len(positive) else None,
                           episodes=int(np.sum((f > 0) & np.r_[True, f[:-1] == 0])),
                           peak=f.max(), impulse=impulse, center_ms=(f @ t)/f.sum()/48 if impulse else None,
                           reversal_ms=t[u < 0][0]/48 if np.any(u < 0) else None, exit=u[-1],
                           gap_ms=(notes[i][0]-notes[i-1][1])*1000 if i else None))
    return events


def spectrum(rate, samples, t, start, stop):
    """Stereo mean-square per two-Hz grid cell. Exclude DC and Nyquist."""
    lo = round(t*rate)+round(start*rate/1000)
    n = round((stop-start)*rate/1000)
    if lo < 0 or lo+n > len(samples) or not 16 <= n <= rate//2 or rate % 2:
        raise ValueError('Invalid time grid')
    win = np.hanning(n)[:, None]
    transform = np.fft.rfft(win*samples[lo:lo+n], n=rate//2, axis=0)
    return np.sum(abs(transform[1:6001])**2, axis=1)/((rate//2)*np.sum(win**2))


FREQ = np.arange(2, 12002, 2)
NEAR = np.min(abs(FREQ[:, None]-LINES), axis=1) <= 10


def masks(key):
    ratio = FREQ/(440.*2**((key-69.)/12.))
    detuning = ratio/np.maximum(1, np.rint(ratio))
    bands = {name: (FREQ >= lo) & (FREQ < hi) for name, (lo, hi) in BANDS.items()}
    if key >= 72:
        bands['outside'] = bands['frame'] & ((detuning < .96) | (detuning > 1.07))
    return bands


def features(z, band):
    values = z[band]
    power = values.sum()
    if not len(values) or not np.isfinite(values).all() or np.any(values < 0):
        raise ValueError('Invalid band')
    p = values/max(1e-30, power)
    return dict(level=fs.db(power), fixed=p[NEAR[band]].sum(),
                concentration=fs.db(max(1., float(len(p)*(p @ p)))),
                top=np.sort(p)[-max(1, round(.04*len(p))):].sum())


def extract(rate, samples, p, offset):
    if (rate not in (44100, 48000) or samples.ndim != 2 or samples.shape[1] != 2 or
            not np.isfinite(samples).all() or not np.isfinite(offset)):
        raise ValueError('Expected finite stereo MAPS or Atelier audio')
    key = p.notes[0][2]
    bands = masks(key)
    origin = p.notes[0][0]+offset
    # M1 reference. The pre-attack spectral window itself uses unfiltered
    # samples, so no acausal filter can smear the opening of a strike into it.
    high = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), samples, axis=0)
    reference = ms.power(ms.slices(rate, high, origin+.020, origin+.160))
    if not reference > 1e-15:
        raise ValueError('Silent first attack')
    background = spectrum(rate, samples, 0., 110, 238)/reference
    bed = {band: fs.db(background[mask].sum()) for band, mask in bands.items()}
    events = []
    for j, note in enumerate(p.notes):
        t = note[0]+offset
        event = {}
        for name, (start, stop) in WINDOWS.items():
            if (stop > 498 and p.style != 'NO') or (j >= 3 and name != 'attack'):
                continue
            z = spectrum(rate, samples, t, start, stop)/reference
            event[name] = {band: features(z, mask) for band, mask in bands.items()}
        events.append(event)
    return dict(bed=bed, events=events)


def aggregate(p, readings):
    """One vector per recording, per window and eligibility rule."""
    ref = readings[0]
    result = {}
    for group, (start, stop) in dict(initial=(0, 1), **RANGES).items():
        if len(p.notes) < stop:
            continue
        for window, row in ref['events'][start].items():
            for name in row:
                values = np.array([[[*r['events'][j][window][name].values()] for r in readings]
                                   for j in range(start, stop)])
                threshold = max(-60., ref['bed'][name]+10)
                for label, keep in (('all', np.ones(stop-start, dtype=bool)), ('snr', values[:, 0, 0] >= threshold)):
                    if not np.any(keep):
                        continue
                    y = values[keep]
                    for i, feature in enumerate(row[name]):
                        if name not in ('frame', 'outside', 'air') and feature != 'level':
                            continue
                        z = y[:, :, i]
                        result[group, window, name, label, feature] = (z.mean(axis=0), abs(z-z[:, :1]).mean(axis=0))
                if window == 'pre':
                    # Establish an early reference for the very same strike.
                    # Both readings share the *recording* floor. Do not form
                    # enormous dB ratios to dither or unrecorded silence.
                    previous = np.array([[r['events'][j]['before'][name]['level'] for r in readings]
                                         for j in range(start, stop)])
                    floor = max(-60., ref['bed'][name])
                    rise = np.maximum(values[:, :, 0], floor)-np.maximum(previous, floor)
                    result[group, window, name, 'all', 'lead'] = (
                        rise.mean(axis=0), abs(rise-rise[:, :1]).mean(axis=0))
                if group != 'initial' and window == 'attack':
                    initial = np.array([r['events'][0][window][name]['level'] for r in readings])
                    change = values[:, :, 0]-initial
                    valid = (values[:, 0, 0] >= threshold) & (initial[0] >= threshold)
                    if valid.any():
                        u = change[valid]
                        result[group, window, name, 'snr', 'excursion'] = (
                            abs(u).mean(axis=0), abs(u-u[:, :1]).mean(axis=0))
    return result


def summarize(groups):
    stats = {}
    for metric, values in sorted(groups.items()):
        keys = np.array([key for key, _ in values])
        series = np.array([vector for _, vector in values])
        levels = series[:, 0].mean(axis=0)
        errors = series[:, 1].mean(axis=0)
        diffs = series[:, 1, 2:]-series[:, 1, 1, None]
        unique = np.unique(keys)
        D = np.array([diffs[keys == key].mean(axis=0) for key in unique])
        stats['/'.join(metric)] = dict(n=len(values), keys=len(unique), levels=levels.round(5).tolist(),
                                       mae=errors[1:].round(5).tolist(),
                                       key_delta=D.mean(axis=0).round(5).tolist(),
                                       improved_keys=np.sum(D < -1e-6, axis=0).tolist())
    return stats


def study(source, candidates, split, styles, workers=2):
    folders = [source, *candidates]
    tables = [{r['id']: r for r in manifest(f, split, styles)} for f in folders]
    if any(t.keys() != tables[0].keys() for t in tables):
        raise ValueError('Unequal comparison sets')
    def one(item):
        rows = [t[item] for t in tables]
        p = performance(rows[0], split)
        filename = item+'.wav'
        ref = ms.maps.ROOT/'key'/filename
        if fs.sha(ref) != p.hashes['wav']:
            raise ValueError('Changed recording')
        readings = [extract(*fs.read(ref, seconds=7), p, rows[0]['offsets_ms'][0]/1000)]
        for folder, r in zip(folders, rows, strict=True):
            path = folder/filename
            if (fs.sha(path) != r['synth'] or r['midi'] != p.hashes['mid'] or r['real'] != p.hashes['wav']
                    or r['offsets_ms'][0] != rows[0]['offsets_ms'][0]):
                raise ValueError('Mismatched synthesis, recording or onset')
            readings.append(extract(*fs.read(path, seconds=7), p, r['offsets_ms'][1]/1000))
        return rows[0], aggregate(p, readings)
    groups = defaultdict(list)
    with ThreadPoolExecutor(workers) as pool:
        for row, scores in pool.map(one, tables[0]):
            key, velocity = row['keys'][0], row['velocities'][0]
            for metric, values in scores.items():
                group, window, band, gate, feature = metric
                # Include every case in the principal comparison. The smaller
                # tables serve only to diagnose noise and timing confounds.
                scopes = ['all']
                if not row['flags'] and band in ('outside', 'frame') and gate == 'snr':
                    scopes.append('clean')
                if row['style'] == 'RE' and window in ('pre', 'before', 'attack', 'gap') and feature in ('level', 'lead', 'excursion'):
                    scopes.append('weak' if velocity < 48 else 'strong')
                    if not row['pedal'] and velocity >= 48:
                        scopes.append('dryStrong')
                for scope in scopes:
                    groups[(row['style'], scope, *metric)].append((key, values))
    return dict(split=split, sources=[fs.sha(f/'results.json') for f in folders],
                conventional=[ms.summary(t.values()) for t in tables], metrics=summarize(groups))


def field_features(rate, raw, key, origin):
    if raw.ndim != 2 or raw.shape[1] != 2 or not np.isfinite(raw).all():
        raise ValueError('Expected a finite stereo signal')
    high = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    reference = ms.power(ms.slices(rate, high, origin+.020, origin+.160))
    if not reference > 1e-15:
        raise ValueError('Silent first attack')
    bands = {name: mask for name, mask in masks(key).items() if name in ('outside', 'frame', 'air')}
    bed = {name: -np.inf for name in bands}
    if origin >= .080:
        background = spectrum(rate, raw, origin, -80, -20)/reference
        bed = {name: fs.db(background[mask].sum()) for name, mask in bands.items()}
    event = {}
    for name, (start, stop) in WINDOWS.items():
        if start >= 0:
            z = spectrum(rate, raw, origin, start, stop)/reference
            event[name] = {band: features(z, mask) for band, mask in bands.items()}
    return dict(bed=bed, events=[event])


def field(source, candidates, split):
    if split not in ('dev', 'check'):
        raise ValueError('Only known instruments')
    folders = [source, *candidates]
    reports = [json.loads((path/'field.json').read_bytes()) for path in folders]
    if any(r['split'] != split or r['options'] for r in reports):
        raise ValueError('Inconsistent field results')
    groups = defaultdict(list)
    regressions = defaultdict(list)
    for entry, *rows in zip(fs.entries(split), *(r['rows'] for r in reports), strict=True):
        instrument, key, velocity, path, expected = entry
        if key < 71:
            if len({r['synth'] for r in rows}) > 1:
                raise ValueError('Unexpected effect on a lower key')
            continue
        digest = fs.sha(path)
        if expected and expected != digest:
            raise ValueError('Changed field recording')
        ref = field_features(*fs.read(path), key, rows[0]['ref_onset'])
        readings = [ref]
        for folder, row in zip(folders, rows, strict=True):
            f = folder/f'{key}-{velocity}.wav'
            if ((row['instrument'], row['key'], row['velocity'], row['source']) != (instrument, key, velocity, digest)
                    or fs.sha(f) != row['synth'] or rows[0]['ref_onset'] != row['ref_onset']):
                raise ValueError('Mismatched field trial')
            readings.append(field_features(*fs.read(f), key, row['synth_onset']))
        p = ms.Performance('key', 'field', 'NO', split, [(0, 3., key, velocity)], [], {})
        for metric, values in aggregate(p, readings).items():
            prefix, window, band, gate, feature = metric
            if gate == 'snr' and not np.isfinite(ref['bed'][band]):
                gate = 'unknown'
            groups[(instrument, window, band, gate, feature)].append((key, values))
        for j, row in enumerate(rows):
            regressions[instrument, j].append(row)
    conventional = {f'{k}/{i}': fs.summary(rows) for (k, i), rows in regressions.items()}
    return dict(split=split, sources=[fs.sha(f/'field.json') for f in folders],
                conventional=conventional, metrics=summarize(groups))


def contacts_summary(rows):
    """Report numerical variation *within* each passage, never across its keys."""
    data = [r['events'] for r in rows]
    if not data or any(len(sequence) != 15 for sequence in data):
        raise ValueError('Incomplete repeated notes')
    out = {}
    for label, (a, b) in RANGES.items():
        group = np.array([[r['gap_ms'] for r in seq[a:b]] for seq in data])
        values = dict(range_ms=[group.min(), group.max()], n=int(group.size),
                      at_most_36=int(np.sum(group <= 36.)), at_most_85=int(np.sum(group <= 85.)))
        for name in ('speed', 'first_ms', 'center_ms', 'reversal_ms', 'last_ms', 'peak', 'impulse', 'exit'):
            x = np.array([[r[name] for r in seq] for seq in data], dtype=float)
            d = x[:, a:b]-x[:, :1]
            if name in ('peak', 'impulse', 'exit'):
                d = 100*d/np.where(x[:, :1] != 0., x[:, :1], np.nan)
            values[name] = dict(valid=int(np.isfinite(d).sum()),
                                max_abs=np.nanmax(abs(d)), mean_abs=np.nanmean(abs(d)),
                                median_of_max=np.nanmedian(np.nanmax(abs(d), axis=1)))
        out[label] = values
    return out


def texture(source, split, workers):
    # Reuse R22a's extraction and summaries without its inventory traversal.
    import repeat_texture as rt

    def one(row):
        p = performance(row, split)
        result = dict(id=p.id, key=p.notes[0][2], velocity=p.notes[0][3], pedal=p.pressed, flags=row['flags'])
        for i, (name, folder, key) in enumerate([('real', ms.maps.ROOT/'key', 'real'), ('test', source, 'synth')]):
            path = folder/(p.id+'.wav')
            if fs.sha(path) != row[key]:
                raise ValueError('Changed texture input')
            result[name] = rt.extract(*fs.read(path, seconds=9), p.notes, row['offsets_ms'][i]/1000)
        return result

    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, manifest(source, split, ['RE'])))
    detail = dict(rows=rows, split=split, source=fs.sha(source/'results.json'),
                  summary=rt.report(rows), unflagged=rt.report([r for r in rows if not r['flags']]))
    return rt.summarize(detail)


def edge(rate, audio, origin, width=12):
    """Power increase over two adjacent windows on a 0.5 ms grid.

    Diagnostic only. The envelope has no view of another strike and makes
    no use of the first strike as a waveform template.
    """
    grid = np.arange(-40., 40.25, .5)
    indices = np.rint(rate*(origin+grid/1000)).astype(int)
    n = round(rate*width/1000)
    start = indices.min()-n
    end = indices.max()+n
    if start < 0 or end > len(audio) or n <= 0:
        raise ValueError('Incomplete timing window')
    samples = audio[start:end]
    total = np.r_[0., np.cumsum(np.mean(samples*samples, axis=1))]
    indices -= start
    left = (total[indices]-total[indices-n])/n
    right = (total[indices+n]-total[indices])/n
    index = np.argmax(right-left)
    contrast = fs.db(right[index])-fs.db(left[index])
    return float(grid[index]), float(contrast)


def onset_variation(rate, raw, p, offset):
    if p.style != 'RE' or len(p.notes) < 3:
        raise ValueError('Need three repeated attacks')
    filtered = sosfiltfilt(butter(3, 1200, 'highpass', fs=rate, output='sos'), raw, axis=0)
    times = np.array([n[0] for n in p.notes[:3]])+offset
    timing = {}
    for width in (6, 12, 24):
        result = np.array([edge(rate, filtered, t, width) for t in times])
        timing[width] = result
    # For a sensitivity check, integrate the same kind of energy on a fixed
    # grid, on a local grid, and with the front edge well inside a wider window.
    key = p.notes[0][2]
    data = {}
    for name, latencies, a, b in [('fixed', np.zeros(3), 5, 37), ('wide', np.zeros(3), -40, 88),
                                  ('local', timing[12][:, 0], 5, 37)]:
        spectra = np.array([spectrum(rate, raw, t, a, b) for t in times+latencies/1000])
        for band, mask in masks(key).items():
            y = spectra[:, mask].sum(axis=1)
            data[name+'/'+band] = float(np.mean([abs(fs.db(x/y[0])) for x in y[1:]]))
    for width, result in timing.items():
        data[f'lag/{width}'] = float(np.mean(abs(result[1:, 0]-result[0, 0])))
        data[f'min_contrast/{width}'] = float(np.min(result[:, 1]))
    data['onsets_ms'] = timing[12][:, 0].tolist()
    return data


def lag_study(source, candidates, split):
    folders = [source, *candidates]
    tables = [{r['id']: r for r in manifest(f, split, ['RE'])} for f in folders]
    if any(t.keys() != tables[0].keys() for t in tables):
        raise ValueError('Unequal timing sets')
    results = []
    for item, row in tables[0].items():
        p = performance(row, split)
        entries = []
        for j, folder in enumerate([ms.maps.ROOT/'key', *folders]):
            test = tables[max(0, j-1)][item]
            path = folder/(item+'.wav')
            if (fs.sha(path) != test['synth' if j else 'real'] or test['midi'] != row['midi'] or
                    test['real'] != row['real'] or test['offsets_ms'][0] != row['offsets_ms'][0]):
                raise ValueError('Invalid timing input')
            entries.append(onset_variation(*fs.read(path, seconds=3), p, test['offsets_ms'][int(j > 0)]/1000))
        results.append(dict(id=item, key=row['keys'][0], velocity=row['velocities'][0],
                            pedal=row['pedal'], flags=row['flags'], data=entries))
    groups = {}
    for label, predicate in (('all', lambda r: True), ('high', lambda r: r['key'] >= 72),
                             ('dryStrong', lambda r: not r['pedal'] and r['velocity'] >= 48),
                             ('highStrong', lambda r: r['key'] >= 72 and r['velocity'] >= 48),
                             ('contrasted', lambda r: r['data'][0]['min_contrast/12'] >= 10.)):
        rows = [r for r in results if predicate(r)]
        series = {}
        for name in results[0]['data'][0]:
            if name == 'onsets_ms':
                continue
            y = np.array([[d[name] for d in r['data']] for r in rows if name in r['data'][0]])
            if len(y):
                series[name] = dict(n=len(y), mean=y.mean(axis=0).tolist(), median=np.median(y, axis=0).tolist())
        groups[label] = series
    return dict(split=split, groups=groups, rows=results)


def launch():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('contact', 'render', 'compare', 'field', 'texture', 'lags'))
    parser.add_argument('source', type=Path, help='existing M1 or field folder for this split')
    parser.add_argument('split', choices=('dev', 'check'))
    parser.add_argument('out', type=Path)
    parser.add_argument('input', type=Path, nargs='*', help='CLI for render/contact, M1 or field folders for comparison')
    parser.add_argument('--styles', choices=STYLES, nargs='+', default=STYLES)
    parser.add_argument('--workers', type=int, choices=(1, 2), default=2)
    a = parser.parse_args()
    if (a.mode == 'texture') != (len(a.input) == 0):
        parser.error('All modes except texture require input paths')
    if a.mode == 'texture':
        save(a.out, texture(a.source, a.split, a.workers))
    elif a.mode == 'lags':
        save(a.out, lag_study(a.source, a.input, a.split))
    elif a.mode == 'field':
        save(a.out, field(a.source, a.input, a.split))
    elif a.mode == 'compare':
        save(a.out, study(a.source, a.input, a.split, a.styles, a.workers))
    else:
        if len(a.input) != 1:
            parser.error('Supply one CLI build')
        log = a.mode == 'contact'
        render(a.input[0], a.source, a.split, a.out, ['RE'] if log else a.styles, a.workers, log)


if __name__ == '__main__':
    launch()
