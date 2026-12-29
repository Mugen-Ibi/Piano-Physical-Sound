"""Only the 402 MAPS performances already measured in V07, in their original order."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

from .collect import ROOT, Batch, field, maps, sources

DEV = 'b58e9d0370385637fc4e5b27ecba1dfcc92166a5f8a4bf9a8d66e79c4866beb4'


def replay(folder, engines, workers):
    baseline = folder/'base/formal/maps/results.json'
    rows = json.loads(baseline.read_text(encoding='utf8'))['rows']
    ordered = '\n'.join(r['id']+' '+r['midi']+' '+r['real'] for r in rows)
    if sha256(ordered.encode()).hexdigest() != DEV:
        raise ValueError('Different MAPS performances')
    models = [Batch(folder/engine/'v.dll') for engine in engines]

    def one(r):
        group = 'random' if r['style'].startswith('P') else 'key'
        path = maps.maps.ROOT/group/r['id']
        midi = path.with_suffix('.mid').read_bytes()
        wave = path.with_suffix('.wav')
        if sha256(midi).hexdigest() != r['midi'] or field.sha(wave) != r['real']:
            raise ValueError(r['id'])
        notes, pedal = maps.parse(midi)
        if maps.partition([note[2] for note in notes]) != 'dev':
            raise ValueError('Unexpected partition')
        perf = maps.Performance(group, r['id'], r['style'], 'dev', notes, pedal,
                                dict(mid=r['midi'], wav=r['real']))
        ref = maps.analyze(wave, perf)
        timeline = maps.parse(midi, timeline=True)
        results = []
        for model in models:
            digest, raw = model.performance(*timeline)
            rate = model.descriptor['rate']
            report = maps.compare(perf, ref, maps.analyze_samples(rate, raw[:9*rate], perf))
            results.append(dict(report, synth=digest))
        return results

    with ThreadPoolExecutor(workers) as pool:
        data = list(pool.map(one, rows))
    for name, model, records in zip(engines, models, zip(*data, strict=True), strict=True):
        dest = folder/name/'formal/maps'
        dest.mkdir(parents=True, exist_ok=False)
        result = dict(version=1, split='dev', options=[], engine=field.sha(folder/name/'v.dll'),
                      style=None, groups=['key', 'random'], summary=maps.summary(records),
                      rows=records, render=model.descriptor)
        with (dest/'results.json').open('x', encoding='utf8') as out:
            json.dump(result, out, indent=1, ensure_ascii=False, allow_nan=False)
            out.write('\n')
        print(name, len(records))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('engines', nargs='+')
    parser.add_argument('--sources', type=Path, default=ROOT)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    sources(args.sources)
    replay(args.folder, args.engines, args.workers)
