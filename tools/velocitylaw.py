"""R20a. Separate MIDI response, acoustic spans and spectral changes.

Requires local development/repeat-test recordings described in docs/rd07.
Run from the project root. MAPS restricted to NO and explicitly selected
keys; no scans of the other performances. Does not download audio.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import tempfile

import numpy as np
from scipy.signal import butter, sosfiltfilt

import acoustics
import ensemble
import feltband as fb
import field_study as fs
import maps_study as ms


def maps_notes(split):
    if split not in ('dev', 'check'):
        raise ValueError('Expected development or repeat test')
    manifest = (ms.maps.ROOT/'key.json').read_text(encoding='utf8')
    if sha256(manifest.encode()).hexdigest() != ms.EXPECTED['key']:
        raise ValueError('Unexpected MAPS manifest')
    hashes = json.loads(manifest)
    for name in sorted(hashes):
        match = ms.maps.KEY.fullmatch(name)
        if not match or match[1] != 'NO' or match[5] != 'mid':
            continue
        key = int(match[4])
        if ms.partition([key]) != split:
            continue
        path = ms.maps.ROOT/'key'/name
        if fs.sha(path) != hashes[name]:
            raise ValueError('MAPS MIDI hash')
        notes, controls = ms.parse(path.read_bytes())
        if len(notes) != 1 or notes[0][2] != key:
            raise ValueError('Unexpected note')
        wav = path.with_suffix('.wav')
        perf = ms.Performance('key', path.stem, 'NO', split, notes, controls,
                              dict(mid=hashes[name], wav=hashes[wav.name]))
        yield fb.Note('MAPS', key, notes[0][3], match[2], wav, hashes[wav.name], perf)


def entries(split):
    if split == 'b1':
        return [fb.Note(name, k, v, str(v), path, fs.sha(path))
                for name, k, v, path, _ in fs.entries(split)]
    notes = list(maps_notes(split))
    if len(notes) != (90 if split == 'dev' else 87):
        raise ValueError('Incomplete MAPS split')
    for name, k, v, path, digest in fs.entries(split):
        notes.append(fb.Note(name, k, v, fb.ROLES[v], path, digest or fs.sha(path)))
    return notes


def pitch_and_partials(x, rate, key):
    nominal = 440 * 2**((key-69)/12)
    f1, b, _ = acoustics.estimate_partials(x, rate, nominal)
    if not f1:
        return {}
    f, p = acoustics.spectrum(x[round(.02*rate):round(.2*rate)], rate)
    valid = (f >= 20) & (f <= 16000)
    result = {'pitch': 1200*np.log2(f1 / nominal)}
    for i in range(1, 9):
        if i > 1 and not b:
            break
        freq = f1*i*np.sqrt((1+(b or 0)*i*i)/(1+(b or 0)))
        if freq > 15900:
            break
        mask = (abs(f-freq) < max(10, freq*.006)) & valid
        result['h'+str(i)] = max(-55., fs.db(p[mask].sum()/p[valid].sum()))
    return result


def observe(rate, raw, key, start=None):
    features, mask = fb.features(rate, raw, start)
    x = sosfiltfilt(butter(3, 20, 'highpass', fs=rate, output='sos'), raw, axis=0)
    if start is None:
        onset = int(np.argmax(abs(x).max(axis=1) >= .12*abs(x).max()))
        good = True
    else:
        onset, good = fb.map_onset(x, rate, start)
    x = x[onset:]
    features.update(peak=fs.db(abs(x[:round(.2*rate)]).max()**2))
    features.update(pitch_and_partials(x, rate, key))
    return features, mask, good

def delta(test, ref):
    return {k: test[k]-ref[k] for k in ref if k in test}


def errors(rows):
    """First reduce spectra and partials inside each observation."""
    metrics = defaultdict(list)
    for row in rows:
        harm = []
        for name, x in row.items():
            if name in ('level', 'peak'):
                continue
            if name in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'h7', 'h8'):
                harm.append(abs(x))
            metrics[name].append((np.mean(abs(x)), np.mean(x)))
        if harm:
            metrics['partial_mae'].append((np.mean(harm), np.mean(harm)))
    return {k: dict(mae=float(np.mean(x, axis=0)[0]), bias=float(np.mean(x, axis=0)[1]), n=len(x))
            for k, x in metrics.items()}


def difference(test, ref):
    d = delta(test, ref)
    for name in ('peak', 'level'):
        d[name+'_span'] = d.pop(name)
    return d


def pair_table(notes, split):
    """One row per key. Never pool groups with different MIDI assignments."""
    pairs = ('PM', 'MF', 'PF') if split != 'b1' else [
        ('12', '111'), ('12', '45'), ('45', '78'), ('78', '111')]
    results = {}
    for a, b in pairs:
        groups = defaultdict(list)
        for group in notes.values():
            if a not in group or b not in group:
                continue
            lo, hi = group[a], group[b]
            if hi['v'] <= lo['v']:
                raise ValueError('Wrong velocity order')
            ref = delta(hi['ref'], lo['ref'])
            test = delta(hi['test'], lo['test'])
            d = difference(test, ref)
            d['reference'] = ref['level']
            d['synthetic'] = test['level']
            groups['all'].append(d)
            if hi['pedal'] == lo['pedal'] and hi['good'] and lo['good']:
                groups['matched'].append(d)
                if ref['level'] >= 6 and test['level'] > 0:
                    for i, k in enumerate(('high2', 'high4')):
                        if hi['snr'][i] and lo['snr'][i]:
                            groups['per10'].append({k: 10*(test[k]/test['level']-ref[k]/ref['level'])})
        if groups:
            results[a+'-'+b] = {k: errors(rows) for k, rows in groups.items()}
    return results


def summary(rows, split):
    by_name = defaultdict(list)
    for row in rows:
        by_name[row['name']].append(row)
    result = {}
    for name, batch in by_name.items():
        details, groups, field = defaultdict(list), defaultdict(dict), []
        for row in batch:
            key, role = row['key'], row['role']
            if role in groups[key]:
                raise ValueError('Duplicate key and dynamic')
            groups[key][role] = row
            d = delta(row['test'], row['ref'])
            for i, band in enumerate(('high2', 'high4')):
                if row['snr'][i]:
                    d[band+'_snr'] = d[band]
            details['all'].append(d)
            details[role].append(d)
            details['low' if key <= 44 else 'mid' if key <= 75 else 'top'].append(d)
            if row.get('field'):
                field.append({'delta': row['field']})
        result[name] = dict(strikes={k: errors(r) for k, r in details.items()},
                            spans=pair_table(groups, split), field=fs.summary(field))
    return result

def measure(exe, split, work, workers=2, cache=None):
    notes = entries(split)
    exe = exe.resolve(strict=True)
    work = work.resolve()
    if not work.is_relative_to(fs.ROOT) or not 1 <= workers <= 3:
        raise ValueError('Use a new local measurement directory and 1-3 workers')
    cache = {} if cache is None else cache
    work.mkdir(parents=True, exist_ok=False)
    for instrument in {n.name for n in notes}:
        (work/instrument).mkdir()
    def one(n):
        start = n.perf.notes[0][0] if n.perf else None
        if n.perf:
            path = ms.render(n.perf, exe, work/n.name, ())
        else:
            path = fs.render(exe, work/n.name, n.key, n.velocity)
        if fs.sha(n.path) != n.digest:
            raise ValueError('Reference changed')
        index = n.digest, n.key, start
        if index not in cache:
            data = fs.read(n.path, seconds=9 if n.perf else 5)
            cache[index] = (*observe(*data, n.key, start), None if n.perf else fs.analyze(*data))
        ref, mask, good, field = cache[index]
        synth = fs.read(path, seconds=9 if n.perf else 5)
        test, _, _ = observe(*synth, n.key, start)
        result = dict(name=n.name, key=n.key, v=n.velocity, role=n.role, ref=ref, test=test,
                      snr=mask, good=good, pedal=n.perf.pressed if n.perf else None,
                      ref_sha=n.digest, test_sha=fs.sha(path))
        if n.perf:
            result['midi_sha'] = n.perf.hashes['mid']
        else:
            result['field'] = fs.compare(field, fs.analyze(*synth))
        return result
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, notes))
    return dict(engine=fs.sha(exe), split=split, summary=summary(rows, split), rows=rows)

def pcd(exe, split, work):
    partition = {'dev': 'dev', 'check': 'holdout'}[split]
    rows = []
    root = fs.ROOT/'build-grand/ref/pcd'
    work.mkdir(parents=True, exist_ok=False)
    for i in ensemble.SPLITS[partition]:
        row = ensemble.evaluate(i, root, work, {'candidate': exe.resolve()})
        rate, x = fs.read(work/f'{i}-candidate.wav', seconds=ensemble.SECONDS)
        row.update(peak=float(abs(x).max()), rate=rate)
        rows.append(row)
    metrics = {k: np.mean([r['candidate']['errors'][k] for r in rows])
               for k in rows[0]['candidate']['errors']}
    metrics['peak'] = max(r['peak'] for r in rows)
    return dict(summary=metrics, rows=rows)


def save(path, data):
    with path.open('x', encoding='utf8') as fp:
        json.dump(data, fp, indent=1, allow_nan=False, default=lambda x: x.tolist())
        fp.write('\n')


def run(exe, split, out, workers, cache=None):
    if out.exists():
        raise FileExistsError(out)
    if Path.cwd().resolve() != fs.ROOT:
        raise ValueError('Run from the project root')
    if not out.resolve().is_relative_to(fs.ROOT):
        raise ValueError('Use a path in the project')
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        result = measure(exe, split, Path(tmp)/'single', workers, cache)
        if split != 'b1':
            result['pcd'] = pcd(exe, split, Path(tmp)/'pcd')
        save(out, result)
    return result


def paired(a, b):
    """Use common partial orders and resample keys, retaining all strengths."""
    if a['split'] != b['split']:
        raise ValueError('Different splits')
    groups = defaultdict(lambda: defaultdict(dict))
    source = ('name', 'key', 'role', 'v', 'pedal', 'snr', 'good', 'midi_sha', 'ref_sha')
    for x, y in zip(a['rows'], b['rows'], strict=True):
        if any(x.get(k) != y.get(k) for k in source):
            raise ValueError('Different references')
        ref = x['ref']
        if ref.keys() != y['ref'].keys() or any(not np.array_equal(ref[k], y['ref'][k]) for k in ref):
            raise ValueError('Different reference descriptors')
        notes = groups[x['name']][x['key']]
        if x['role'] in notes:
            raise ValueError('Duplicate observation')
        notes[x['role']] = (ref, x['test'], y['test'], x.get('field'), y.get('field'))
    rng = np.random.default_rng(20261226)
    result = {}
    for name, keys in groups.items():
        per_key = defaultdict(list)
        for notes in keys.values():
            observations = defaultdict(list)
            for ref, x, y, fx, fy in notes.values():
                for k in ('erb', 'high2', 'high4', 'center', 'onset', 'pitch'):
                    if all(k in o for o in (ref, x, y)):
                        observations[k].append([np.abs(np.asarray(t[k])-ref[k]).mean() for t in (x, y)])
                h = ['h'+str(i) for i in range(1, 9) if all('h'+str(i) in o for o in (ref, x, y))]
                if h:
                    observations['partial'].append([np.mean([abs(t[k]-ref[k]) for k in h]) for t in (x, y)])
                if fx:
                    for k in ('late', 'end', 'mean_erb_mae'):
                        observations[k].append([abs(fx[k]), abs(fy[k])])
            lo, hi = ('12', '111') if name == 'BiVib' else ('P', 'F')
            if lo in notes and hi in notes:
                for k in ('level', 'peak', 'high2', 'high4'):
                    r, x, y = [v[k]-u[k] for u, v in zip(notes[lo][:3], notes[hi][:3])]
                    observations[k+'_span'].append([abs(x-r), abs(y-r)])
            for k, values in observations.items():
                per_key[k].append(np.asarray(values))
        stats = {}
        for k, units in per_key.items():
            counts = np.array([len(t) for t in units])
            totals = np.array([t.sum(axis=0) for t in units])
            ia, ib = totals.sum(axis=0)/counts.sum()
            ix = rng.integers(0, len(counts), (4096, len(counts)))
            differences = totals[:, 1]-totals[:, 0]
            draws = differences[ix].sum(axis=1)/counts[ix].sum(axis=1)
            stats[k] = dict(n=int(counts.sum()), keys=len(counts), base=ia, candidate=ib,
                            difference=ib-ia, interval=np.quantile(draws, [.025, .975]).tolist(),
                            better_keys=int((differences < 0).sum()))
        result[name] = stats
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('exe', type=Path)
    parser.add_argument('split', choices=('dev', 'check', 'b1'))
    parser.add_argument('out', type=Path)
    parser.add_argument('--workers', type=int, choices=(1, 2, 3), default=2)
    args = parser.parse_args()
    run(args.exe, args.split, args.out, args.workers)
