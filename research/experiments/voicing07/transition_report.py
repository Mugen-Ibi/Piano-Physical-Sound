"""Check and collate the H, I, J replay. All file inputs are local aggregates."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .report import field, inspect, read

NAMES = ['base', 'boardH', 'boardI', 'boardJ']
TARGETS = ['boardI', 'boardJ']


def compact(data):
    return json.dumps(data, allow_nan=False, separators=(',', ':'))


def lines(path, rows):
    with path.open('x', encoding='utf8', newline='\n') as out:
        for row in rows:
            print(compact(row), file=out)


def stats(values):
    x = abs(np.asarray(values))
    return dict(n=len(x), mae=x.mean(axis=0).round(5).tolist(),
                closer_base=(x < x[:, :1]).sum(axis=0).tolist(),
                closer_H=(x < x[:, 1:2]).sum(axis=0).tolist())


def details(folder):
    attack = read(folder/'attack/details.json')
    data = {}
    for inst in ['Plath', 'Iowa', 'BiVib']:
        split = 'b1' if inst == 'BiVib' else 'dev'
        reports = [read(folder/name/'formal'/split/'field.json')['rows'] for name in NAMES]
        matched = [rr for rr in zip(*reports, strict=True) if rr[0]['instrument'] == inst]
        for rr in matched:
            if len({(r['source'], r['key'], r['velocity']) for r in rr}) != 1:
                raise ValueError('Different notes')
        outside = [rr for rr in matched if not 66 <= rr[0]['key'] <= 77]
        if any(len({r['synth'] for r in rr[1:]}) != 1 for rr in outside):
            raise ValueError('Change outside transition')
        data[inst] = dict(n=len(matched), outside_equal=len(outside))
        for lo, hi in [(66, 68), (69, 75), (76, 80)]:
            selected = [rr for rr in matched if lo <= rr[0]['key'] <= hi]
            rows = [r for r in attack if r['source'] == inst and lo <= r['key'] <= hi]
            if not selected:
                continue
            if len(rows) != len(selected):
                raise ValueError('Different attack subset')
            region = {key: stats([[e[key] for e in r['error']] for r in rows])
                      for key in ['attack', 'fixed', 'initial', 'air', 'late']}
            for metric in ['attack', 'mean_erb_mae', 'late', 'end']:
                region['field_'+metric] = stats([[r['delta'][metric] for r in rr] for rr in selected])
            data[inst][f'{lo}-{hi}'] = region
    reports = [read(folder/name/'formal/maps/results.json')['rows'] for name in NAMES]
    maps = data['maps'] = {}
    for style in ['NO', 'ST', 'RE', 'chord']:
        matched = [rr for rr in zip(*reports, strict=True)
                   if ('chord' if rr[0]['style'].startswith('P') else rr[0]['style']) == style]
        chosen = [rr for rr in matched if any(66 <= k <= 77 for k in rr[0]['keys'])]
        item = maps[style] = dict(n=len(matched), in_range=len(chosen))
        if chosen:
            for key in ['attack', 'envelope_mae', 'off_30', 'off_150', 'rise_mae']:
                rows = [[r['delta'][key] for r in rr] for rr in chosen if key in rr[0]['delta']]
                if rows:
                    item[key] = stats(rows)
        item['changed_H'] = [sum(rr[i]['synth'] != rr[1]['synth'] for rr in matched) for i in (2, 3)]
    return data


def pack(folder, output):
    hashes = [field.sha(folder/name/'v.dll') for name in NAMES]
    comparisons = []
    for name in NAMES:
        reports = {split: inspect(folder, name, split) for split in ['dev', 'b1', 'maps']}
        if not all(reports.values()):
            raise ValueError('Incomplete measurements')
        comparisons.append(dict(id=name, **reports))
    attack = read(folder/'attack/attack.json')
    if attack['engines'] != hashes or attack['sha'] != field.sha(folder/'attack/details.json'):
        raise ValueError('Mismatched onset data')
    music = [json.loads(row) for row in (folder/'music.jsonl').read_text().splitlines()]
    if [r['sha'] for r in music] != [field.sha(folder/n/'steps.wav') for n in NAMES]:
        raise ValueError('Mismatched performance')
    models, dynamics = [], []
    for name in TARGETS:
        trial = folder/name
        projection = (trial/'projection.h').read_text(encoding='utf8').encode()
        models.append(dict(id=name, parent='0513a17', dll=field.sha(trial/'v.dll'),
                           steps=field.sha(trial/'steps.wav'), projection=sha256(projection).hexdigest(),
                           patch=(trial/'candidate.patch').read_text(encoding='utf8')))
        results = [read(f) for f in sorted(trial.glob('check-*.jsonl'))]
        observed = {(r['rate'], r['soft'], r['dynamics']) for r in results}
        expected = {(rate, 0, 100) for rate in [44100, 48000, 96000]}
        expected.update((48000, s, d) for s, d in [(64, 100), (127, 100), (0, 60), (0, 140)])
        if len(results) != 7 or observed != expected or any(not r['pass'] for r in results):
            raise ValueError('Check dynamic sweeps')
        dynamics.extend(dict(id=name, **r) for r in results)
    outputs = dict(attack=attack, energy=read(folder/'energy.json'), range=read(folder/'range.json'),
                   detail=details(folder))
    if any(outputs[k]['sha'] != hashes for k in ['energy', 'range']):
        raise ValueError('Different DLL order')
    output.mkdir(parents=True, exist_ok=False)
    for name, rows in dict(models=models, comparison=comparisons, music=music, dynamics=dynamics).items():
        lines(output/(name+'.jsonl'), rows)
    for name, data in outputs.items():
        lines(output/(name+'.json'), [data])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    pack(args.folder, args.output)
