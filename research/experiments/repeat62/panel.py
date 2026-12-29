"""R62: fixed R48 development panel. All sound files written here are synthetic."""

import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.signal import butter, correlate, sosfilt

from research.experiments.strike48 import cohort as c
from research.framework import pcm, render
from research.framework.provenance import digest

RATE = pcm.RATE
NAMES = ('base', 'return')


def late(rate, raw, perf, analysis):
    # Same lag for both stereo channels. Do not choose the largest gain.
    x = sosfilt(butter(4, 1500, 'high', fs=rate, output='sos'), raw[:6*rate], axis=0)
    on = np.rint((np.array(perf.notes)[:, 0] + analysis['offset']) * rate).astype(int)
    n, w = round(.026*rate), round(.023*rate)
    a = x[on[0]:on[0]+n]
    values = []
    for t in on[-6:]:
        q = x[t-w:t+n+w]
        p = np.cumsum(np.r_[0, (q*q).sum(axis=1)])
        dot = sum(correlate(q[:, j], a[:, j], mode='valid') for j in range(2))
        rho = dot / np.sqrt((p[n:]-p[:-n]) * (a*a).sum())
        values.append(rho.max())
    return np.array(analysis['attacks'][-6:]), float(np.mean(values))


def pair(row, models):
    perf, wav, gesture = c.performance(row)
    hashes, signals = zip(*(model.performance(*gesture) for model in models), strict=True)
    c.require(np.array_equal(signals[0][:RATE], signals[1][:RATE]), 'First strike changed')
    record = dict(id=row['id'], hashes=hashes)
    if row['style'] != 'RE':
        c.require(len(set(row['keys'])) == len(row['keys']) and hashes[0] == hashes[1], 'Control changed')
        return record
    rate, raw = c.m.fs.read(wav, seconds=6)
    ref = c.m.analyze(wav, perf)
    target, rho = late(rate, raw, perf, ref)
    record.update(key=row['keys'][0], velocity=row['velocities'][0], pedal=perf.pressed,
                  flags=row['flags'], real_rho=rho, real_sd=target.std())
    for name, signal in zip(NAMES, signals, strict=True):
        study = c.m.analyze_samples(RATE, signal[:9*RATE], perf)
        values, corr = late(RATE, signal, perf, study)
        data = c.m.compare(perf, ref, study)
        c.require(data['flags'] == row['flags'], 'Changed flags')
        record[name] = data['delta'] | dict(
            level6=np.mean(abs(values-target)), sd6=abs(values.std()-target.std()),
            rho6=abs(corr-rho), rho=corr, sd=values.std(), bias=np.mean(values-target))
    return record


def summary(rows):
    def panel(group):
        result = {'n': len(group), 'changed': sum(a['hashes'][0] != a['hashes'][1] for a in group)}
        for key in ('level6', 'sd6', 'rho6', 'rise_mae', 'strike_mae', 'spectrum_mae', 'envelope_mae'):
            a, b = np.array([[r[t][key] for r in group] for t in NAMES])
            result[key] = [round(a.mean(), 6), round(b.mean(), 6), int(sum(b<a)), int(sum(b>a))]
        for key in ('rho', 'sd'):
            result[key] = [round(np.mean([r['real_'+key] for r in group]), 6)] + [
                round(np.mean([r[t][key] for r in group]), 6) for t in NAMES]
        return result
    weak = [r for r in rows if r['velocity'] < 60]
    report = dict(all=panel(rows), weak=panel(weak), clear=panel([r for r in weak if not r['flags']]),
                  medium_strong=panel([r for r in rows if r not in weak]))
    for label, group in (('bass', lambda k: k < 45), ('mid', lambda k: 45 <= k < 76),
                         ('high', lambda k: k >= 76)):
        report[label] = panel([r for r in rows if group(r['key'])])
    return report


def save(path, obj):
    with path.open('x', encoding='utf8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, allow_nan=False, indent=2)
        f.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sources', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    c.m.maps.ROOT = args.sources.resolve() / 'build-rd-ref/maps'
    c.c.BASELINE = args.sources.resolve() / 'out/rd07/mapsdevr32'
    rows = c.panels()['r32']['rows']
    libs = [Path('build-'+t)/'Release/atelier_engine.dll' for t in NAMES]
    models = [render.Batch(p.resolve(), backend='avx2') for p in libs]
    with ThreadPoolExecutor(3) as pool:
        pairs = list(pool.map(lambda row: pair(row, models), rows))
    repeats = [r for r in pairs if 'velocity' in r]
    c.require(len(repeats) == 28 and len(pairs) == 402, 'Wrong panel')
    save(args.out/'pairs.json', pairs)
    save(args.out/'panel.json', dict(
        R48=c.PINS['r32'], render=models[0].descriptor, dll=[digest(p) for p in libs],
        pairs=digest(args.out/'pairs.json'), counts=Counter(r['style'] for r in rows),
        scores=summary(repeats)))


if __name__ == '__main__':
    main()
