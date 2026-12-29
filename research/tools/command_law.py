"""R28. Diagnose playing dynamics in R20a and B1 reports.

No audio is downloaded. The optional noise audit reads only the 880 open-lid
grand recordings already used in B1. The normal paired comparisons use JSON.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import difflib
from hashlib import sha256
from pathlib import Path
import json
import tempfile

import numpy as np
from scipy.signal import butter, sosfiltfilt

import ensemble
import field_compare as fc
import field_study as fs
import maps_study as ms
import velocitylaw as vl


REGISTERS = dict(all=(21, 108), low=(21, 44), mid=(45, 75), high=(76, 108))
COMMANDS = tuple(range(12, 112, 11))
BUILDER_SHA = '38dd7bdb7e3da9af9844c1020f1ee7b362e894c0293443b1935fe715122ce447'
RESERVE_SHA = '49aae17f40f7743481b3f2370050fcb5daf8c7851ada98b0723a54cd1c734207'


def load(path):
    return json.loads(Path(path).read_text(encoding='utf8'))


def portable_patch(path, header):
    """Rebase only an unchanged helper, without editing the target or executing report code."""
    if (path.is_absolute() or '..' in path.parts or not path.resolve().is_relative_to(Path.cwd())
            or path.with_name('rd28_work.h').exists() or path.suffix not in ('.cpp', '.h', '.hpp')):
        raise ValueError('Choose a project-relative source with no R28 header')
    source = path.read_text(encoding='utf8')
    marker = 'std::array<float, 128> hammerSpeeds(int key) {'
    if source.count(marker) != 1 or 'applyWorkReserve' in source or 'rd28_work.h' in source:
        raise ValueError('Expected one unmodified speed-table builder')
    start = source.index(marker)
    end = source.index('\n}', start)+2
    original = source[start:end]
    if (sha256(original.encode()).hexdigest() != BUILDER_SHA or
            sha256(header.encode()).hexdigest() != RESERVE_SHA):
        raise ValueError('Builder or research header changed. Review units and layout manually.')
    body = original.replace('    return table;',
                            '    atelier::rd28::applyWorkReserve(key, table);\n    return table;')
    out = '#include "rd28_work.h"\n'+source[:start]+body+source[end:]
    def patch(a, b, left, right):
        return ''.join(difflib.unified_diff(a.splitlines(True), b.splitlines(True),
                                            fromfile=left, tofile=right))
    neighbor = path.with_name('rd28_work.h').as_posix()
    return (patch('', header, '/dev/null', 'b/'+neighbor)
            + patch(source, out, 'a/'+path.as_posix(), 'b/'+path.as_posix()))


def compact(x):
    """Round aggregate values only, not inputs to the analysis."""
    if isinstance(x, dict):
        return {k: compact(v) for k, v in x.items()}
    if isinstance(x, (list, tuple, np.ndarray)):
        return [compact(v) for v in x]
    if isinstance(x, (float, np.floating)):
        return round(float(x), 6)
    if isinstance(x, np.integer):
        return int(x)
    return x


def describe(spans):
    """Rows are pairs of a key number and a (recorded, baseline, test) span."""
    if not spans:
        return {}
    keys, triples = zip(*spans)
    if len(keys) != len(set(keys)):
        raise ValueError('Duplicate key in contrast')
    x = np.asarray(triples, dtype=float)
    if x.shape != (len(keys), 3) or not np.isfinite(x).all():
        raise ValueError('Invalid contrast')
    errors = x[:, 1:] - x[:, :1]
    data = [(key, None, {'span': pair}) for key, pair in zip(keys, errors)]
    result = fc.describe(data, metrics=['span'])['span']
    result.update(levels=x.mean(axis=0), reversed=(x < 0).sum(axis=0),
                  flat_within_1=(np.abs(x) < 1).sum(axis=0))
    return result


def pcd_pair(a, b):
    if a['split'] not in ('dev', 'check') or a['split'] != b['split']:
        raise ValueError('Incompatible splits')
    expected = ensemble.SPLITS['dev' if a['split'] == 'dev' else 'holdout']
    groups = [t['pcd']['rows'] for t in (a, b)]
    if any(tuple(r['id'] for r in rows) != expected for rows in groups):
        raise ValueError('Unexpected PCD material')
    fields = ('reference', 'wav_sha256', 'csv_sha256', 'score_sha256',
              'notes', 'active_frames', 'frames', 'clipped_overlaps')
    details = []
    for left, right in zip(*groups, strict=True):
        if any(left[f] != right[f] for f in fields):
            raise ValueError('Different input to PCD')
        levels = [left['reference']['dynamic_range_db']]
        levels += [r['candidate']['values']['dynamic_range_db'] for r in (left, right)]
        details.append(dict(id=left['id'], dynamic_range=levels))
    return dict(rows=details, means=[t['pcd']['summary'] for t in (a, b)])


def notes_pair(a, b):
    """The R20a pairing also verifies shared sources, masks and pedal states."""
    if a['split'] not in ('dev', 'check'):
        raise ValueError('Expected development or repeated test')
    primary = vl.paired(a, b)
    groups = defaultdict(lambda: defaultdict(dict))
    for x, y in zip(a['rows'], b['rows'], strict=True):
        groups[x['name']][x['key']][x['role']] = x, y
    results = {}
    for name, group in groups.items():
        contrasts, strata = {}, {}
        for label, (lo, hi) in REGISTERS.items():
            batch = [(k, r) for k, r in group.items() if lo <= k <= hi]
            if not batch:
                continue
            for first, last in ('PM', 'MF', 'PF'):
                spans = defaultdict(list)
                for key, entries in batch:
                    if first not in entries or last not in entries:
                        continue
                    p, q = entries[first], entries[last]
                    if p[0]['v'] >= q[0]['v']:
                        raise ValueError('Wrong command order')
                    matched = p[0]['pedal'] == q[0]['pedal'] and p[0]['good'] and q[0]['good']
                    def values(notes):
                        return notes[0]['ref'], notes[0]['test'], notes[1]['test']
                    for metric in ('level', 'onset', 'high2', 'high4', 'peak'):
                        def feature(s):
                            return s['level'] + s['onset'] if metric == 'onset' else s[metric]
                        change = [feature(v)-feature(u) for u, v in zip(values(p), values(q))]
                        spans['attack' if metric == 'onset' else metric].append((key, change))
                        if matched and metric == 'level':
                            spans['matched'].append((key, change))
                if spans:
                    contrasts[label+'_'+first+last] = {k: describe(v) for k, v in spans.items()}
            obs = defaultdict(list)
            for key, entries in batch:
                for role, (left, right) in entries.items():
                    ref = left['ref']
                    values = {}
                    for metric in ('onset', 'attack2', 'high2', 'high4', 'center'):
                        diff = [r['test'][metric]-ref[metric] for r in (left, right)]
                        values[metric] = diff
                        if metric in ('high2', 'high4') and left['snr'][int(metric == 'high4')]:
                            values[metric+'_snr'] = diff
                    obs[role].append((key, None, values))
            strata[label] = {r: fc.describe(data, metrics=sorted({m for _, _, v in data for m in v}),
                                            draws=0) for r, data in obs.items()}
        results[name] = dict(primary=primary[name], contrasts=contrasts, strata=strata)
    return dict(split=a['split'], engines=[a['engine'], b['engine']], instruments=results,
                pcd=pcd_pair(a, b))


def b1_table(report):
    if (report['split'] != 'b1' or report['version'] != fs.VERSION or
            [tuple(w) for w in report['windows_ms']] != fs.WINDOWS or
            report['bands_hz'] != fs.BANDS.tolist()):
        raise ValueError('Expected B1 standard field measurements')
    table = fc.index(report)
    expected = {('BiVib', k, v) for k in range(21, 109) for v in COMMANDS}
    if set(table) != expected:
        raise ValueError('Expected complete grand grid')
    return {(k, v): table['BiVib', k, v] for _, k, v in expected}


def b1_contrast(a, b, keys, start, stop, window):
    """For a non-body window recover levels by adding relative envelopes."""
    if start >= stop:
        raise ValueError('Expected increasing commands')
    def relative(envelope):
        if window == 'first200':
            # Adjacent rectangular windows, both expressed relative to the body.
            return fs.db(.1*10**(envelope[0]/10)+.9)
        return envelope[window]
    def levels(k, v):
        x, y = a[k, v], b[k, v]
        recorded = x['ref_dbfs'] + relative(x['ref_db'])
        return np.array([recorded]+[r['ref_dbfs'] + r['delta']['level'] + relative(r['test_db'])
                                   for r in (x, y)])
    return describe([(k, levels(k, stop)-levels(k, start)) for k in keys])


def step_directions(a, b, keys):
    """Count recorded and two synthetic decreases across all nine neighbors."""
    def levels(k, v):
        x, y = a[k, v], b[k, v]
        ref = np.asarray(x['ref_db']) + x['ref_dbfs']
        synth = [np.asarray(r['test_db']) + r['ref_dbfs'] + r['delta']['level'] for r in (x, y)]
        return np.stack([ref, *synth])
    data = np.array([[levels(k, v) for v in COMMANDS] for k in keys])
    if not np.isfinite(data).all() or data.shape[3] != len(fs.WINDOWS):
        raise ValueError('Invalid envelopes')
    return (np.diff(data, axis=1) < 0).sum(axis=(0, 1))


def b1_pair(first, second):
    a, b = b1_table(first), b1_table(second)
    rows = fc.descriptors(first, second)['BiVib']
    study = {}
    for label, (lo, hi) in REGISTERS.items():
        keys = range(lo, hi+1)
        cells = [r for r in rows if r[0] in keys]
        metrics = ('attack', 'attack_high', 'body_high', 'late_high', 'body_erb_mae',
                   'mean_erb_mae', 'early', 'late', 'end', 'dynamic_span', 'high_span')
        overview = fc.describe(cells+fc.spans(cells), metrics=metrics)
        curves = {}
        for i, window in enumerate(('attack', 'body', 'early', 'fall', 'late', 'tail', 'end')):
            if window == 'tail':
                continue
            pairs = [(12, 111), (12, 45), (45, 78), (78, 111)]
            if window == 'body':
                pairs += list(zip(COMMANDS, COMMANDS[1:]))
            curves[window] = {f'{x}_{y}': b1_contrast(a, b, keys, x, y, i) for x, y in pairs}
        curves['first200'] = {'12_111': b1_contrast(a, b, keys, 12, 111, 'first200')}
        by_command = {str(v): fc.describe([r for r in cells if r[1] == v], metrics=metrics,
                                          draws=0) for v in COMMANDS}
        study[label] = dict(overview=overview, curves=curves, by_command=by_command,
                            decreases=step_directions(a, b, keys))
    return dict(engines=[first['engine'], second['engine']],
                options=[first['options'], second['options']], registers=study)


def noise_features(rate, first, last, onset, key):
    """Keep the published alignment, estimate a *proxy* floor far after attack."""
    def clean(x):
        if x.ndim != 2 or x.shape[1] != 2 or not np.isfinite(x).all():
            raise ValueError('Expected finite stereo')
        return sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), x, axis=0)
    def power(x):
        # Use the same 180 ms Hann weighting in all frequency comparisons.
        w = np.hanning(len(x))
        spectrum = np.sum(abs(np.fft.rfft(x.T*w))**2, axis=0)/(len(w)*np.dot(w, w))
        f = np.fft.rfftfreq(len(x), 1/rate)
        bands = [np.mean(x*x)] + [spectrum[(f >= lo) & (f < 16000)].sum() for lo in (2000, 4000)]
        return np.asarray(bands), spectrum, f
    i, n = round(onset*rate), round(.18*rate)
    if i < 0 or i+round(.2*rate) > len(first) or len(last) < rate or np.max(abs(last)) == 0:
        raise ValueError('Unavailable noise or body interval')
    initial, tail = clean(first), clean(last)
    block = initial[i+round(.02*rate):i+round(.02*rate)+n]
    signal, spec, freq = power(block)
    # Final 1.0 to 0.2 s, omitting endpoints of each 200 ms block.
    proxy = np.median([power(tail[j:j+n])[0] for j in
                       [len(tail)-rate+round(t*rate) for t in (.01, .21, .41, .61)]], axis=0)
    if np.any(proxy <= 0):
        raise ValueError('Silent proxy')
    f0 = 440 * 2**((key-69)/12)
    valid = (freq >= 20) & (freq < 16000)
    # First eight nominal harmonics. The mask tolerates stretch but is
    # deliberately not adapted to peaks in these recordings.
    match = np.zeros(len(spec), dtype=bool)
    for f in f0*np.arange(1, 9):
        match |= abs(freq-f) < max(9, .035*f)
    coverage = spec[match & valid].sum()/spec[valid].sum()
    _, field, _ = fs.frame(block, rate)
    return dict(margin=fs.db(signal)-fs.db(proxy), proxy=fs.db(proxy),
                high2=fs.db(field[5:, :2].sum()),
                harmonic_fraction=coverage, level=fs.db(signal[0]),
                peak=fs.db(abs(initial[i:i+round(.2*rate)]).max()**2),
                clipped=int(np.count_nonzero(abs(first) >= 1-2**-23)))


def audit_grand(report):
    """Only B1. Check source identities before looking at the final second."""
    import soundfile as sf
    table = b1_table(report)
    def read(unit):
        k, v = unit
        row = table[unit]
        path = fs.ROOT/'build-rd-ref/bivib/open'/f'{k}-{v}.wav'
        if fs.sha(path) != row['source']:
            raise ValueError('Changed B1 source')
        with sf.SoundFile(path) as stream:
            rate = stream.samplerate
            if rate != 96000 or len(stream) < 7*rate:
                raise ValueError('Short or unexpected B1 recording')
            first = stream.read(5*rate)
            stream.seek(-2*rate, 2)
            last = stream.read()
        data = noise_features(rate, first, last, row['ref_onset'], k)
        if abs(data['level']-row['ref_dbfs']) > 1e-4:
            raise ValueError('Different onset or level')
        return dict(key=k, velocity=v, source=row['source'], **data)
    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(read, sorted(table)))


def noise_summary(audit, report):
    table = b1_table(report)
    rows = {(r['key'], r['velocity']): r for r in audit}
    if (len(rows) != len(audit) or set(rows) != set(table) or
            any(rows[u]['source'] != table[u]['source'] for u in rows)):
        raise ValueError('Unpaired B1 noise audit')
    def group(keys, v):
        margin = np.array([rows[k, v]['margin'] for k in keys])
        share = np.array([rows[k, v]['harmonic_fraction'] for k in keys])
        good = margin[:, 0] >= 18
        return dict(n=len(keys), margins_10_50_90=np.quantile(margin, [.1, .5, .9], axis=0),
                    share_10_50_90=np.quantile(share, [.1, .5, .9]), below18=int((~good).sum()),
                    below10=(margin < 10).sum(axis=0), below10pct=int((share < .10).sum()),
                    clipped=sum(rows[k, v]['clipped'] for k in keys))
    def register(lo, hi):
        keys = range(lo, hi+1)
        eligible = [k for k in keys if min(rows[k, v]['margin'][0] for v in (12, 111)) >= 18]
        def correction(k, v):
            return 10*np.log10(1-10**(-rows[k, v]['margin'][0]/10))
        bias = [correction(k, 111)-correction(k, 12) for k in eligible]
        def spans(metric):
            return [rows[k, 111][metric]-rows[k, 12][metric] for k in keys]
        return dict(eligible=len(eligible), stationary_gain_db=np.mean(bias) if bias else None,
                    body_span=np.mean(spans('level')), peak_span=np.mean(spans('peak')),
                    by_command={str(v): group(keys, v) for v in COMMANDS})
    return {label: register(*bounds) for label, bounds in REGISTERS.items()}


def response(audit, first, second):
    """High-band response per 10 dB and the A4 level curve, no refitting."""
    a, b = b1_table(first), b1_table(second)
    fc.descriptors(first, second)
    summary = noise_summary(audit, first)
    rows = {(r['key'], r['velocity']): r for r in audit}
    def values(k, v, name, error):
        item = k, v
        return rows[item][name]+np.array([0., a[item]['delta'][error], b[item]['delta'][error]])
    for label, (lo, hi) in REGISTERS.items():
        slopes = defaultdict(list)
        for k in range(lo, hi+1):
            change = values(k, 111, 'level', 'level')-values(k, 12, 'level', 'level')
            high = values(k, 111, 'high2', 'body_high')-values(k, 12, 'high2', 'body_high')
            if change[0] >= 6 and min(change[1:]) > 0:
                slopes['per10'].append((k, high*10/change))
                if min(rows[k, v]['margin'][1] for v in (12, 111)) >= 10:
                    slopes['per10_clear'].append((k, high*10/change))
            if min(rows[k, v]['margin'][0] for v in (12, 111)) >= 18:
                slopes['body_clear'].append((k, change))
        summary[label]['checks'] = {k: describe(v) for k, v in slopes.items()}
    summary['a4'] = {str(v): values(69, v, 'level', 'level')-values(69, 12, 'level', 'level')
                     for v in COMMANDS}
    return summary


def action_notes(split):
    """Select only the known single-key trials *before* opening any MIDI or WAV."""
    if split not in ('dev', 'check'):
        raise ValueError('Unrecognized split')
    text = (ms.maps.ROOT/'key.json').read_text(encoding='utf8')
    if sha256(text.encode()).hexdigest() != ms.EXPECTED['key']:
        raise ValueError('Unexpected manifest')
    files = json.loads(text)
    for name in sorted(files):
        match = ms.maps.KEY.fullmatch(name)
        if not match or match[5] != 'mid':
            continue
        key = int(match[4])
        if ms.partition([key]) != split:
            continue
        path = ms.maps.ROOT/'key'/name
        if fs.sha(path) != files[name]:
            raise ValueError('Changed MIDI')
        notes, pedal = ms.parse(path.read_bytes())
        if len(notes) != (15 if match[1] == 'RE' else 1) or {r[2] for r in notes} != {key}:
            raise ValueError('Unexpected performance')
        yield ms.Performance('key', path.stem, match[1], split, notes, pedal,
                             dict(mid=files[name], wav=files[path.with_suffix('.wav').name]))


def actions(first, second, split, work):
    """Check onset, damping and restrikes using the unchanged M1 analysis."""
    performances = list(action_notes(split))
    expected = (90, 90, 28) if split == 'dev' else (87, 87, 20)
    if tuple(sum(p.style == s for p in performances) for s in ('NO', 'ST', 'RE')) != expected:
        raise ValueError('Incomplete actions')
    engines = [Path(p).resolve(strict=True) for p in (first, second)]
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        dirs = [Path(tmp)/t for t in ('first', 'second')]
        for folder in dirs:
            folder.mkdir()
        def one(p):
            ref = ms.maps.ROOT/'key'/(p.id+'.wav')
            if fs.sha(ref) != p.hashes['wav']:
                raise ValueError('Changed recording')
            real = ms.analyze(ref, p)
            out = []
            for exe, folder in zip(engines, dirs):
                path = ms.render(p, exe, folder, ())
                row = ms.compare(p, real, ms.analyze(path, p))
                row['synth'] = fs.sha(path)
                out.append(row)
            return out
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(one, performances))
    summary = {}
    for style in ('NO', 'ST', 'RE'):
        batch = [(a, b) for a, b in results if a['style'] == style]
        changed = [(a, b) for a, b in batch if a['synth'] != b['synth']]
        def summarize(pairs):
            return [ms.summary(list(rows))[style] for rows in zip(*pairs)]
        summary[style] = dict(n=len(batch), affected=len(changed), all=summarize(batch),
                              affected_only=summarize(changed))
    return dict(split=split, engines=[fs.sha(p) for p in engines], summary=summary, rows=results)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('notes', 'b1', 'audit', 'noise', 'actions', 'patch'))
    p.add_argument('first', type=Path)
    p.add_argument('second', type=Path, nargs='?')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--split', choices=('dev', 'check'))
    args = p.parse_args()
    if (args.action in ('audit', 'patch')) != (args.second is None):
        p.error('Use one input for audit or patch and two inputs otherwise')
    if args.action == 'patch':
        header = load(fs.ROOT/'research/measurements/rd07/command-law.json')['support']['rd28_work.h']
        diff = portable_patch(args.first, header)
        with args.out.open('x', encoding='utf8', newline='\n') as stream:
            stream.write(diff)
        raise SystemExit
    if args.action == 'actions':
        if not args.split:
            p.error('Specify the action split')
        result = actions(args.first, args.second, args.split, args.out.parent)
    else:
        data = [load(path) for path in (args.first, args.second) if path is not None]
        result = {'notes': notes_pair, 'b1': b1_pair, 'audit': audit_grand,
                  'noise': noise_summary}[args.action](*data)
    vl.save(args.out, result if args.action == 'audit' else compact(result))
