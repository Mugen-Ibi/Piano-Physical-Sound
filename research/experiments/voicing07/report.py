"""Collect portable aggregates from the paired V07 measurements, without audio."""
import argparse
import json
from pathlib import Path

from .collect import field
import field_compare

METRICS = ('attack', 'early', 'fall', 'late', 'end', 'dynamic_span', 'high_span', 'mean_erb_mae',
           'attack_erb_mae', 'body_erb_mae', 'early_erb_mae', 'fall_erb_mae', 'late_erb_mae',
           'body_high', 'width_mae', 'beat')
MAPS = ('attack', 'envelope_mae', 'spectrum_mae', 'air_mae', 'rise_mae', 'strike_mae', 'off_30', 'side_mae')


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def isolated(before, candidate):
    result = {}
    covered = field_compare.descriptors(before, candidate)
    for instrument, rows in covered.items():
        for group, low, high in [('all', 21, 108), ('mid', 45, 75), ('high', 76, 108)]:
            subset = [(k, v, pair) for k, v, pair in rows if low <= k <= high]
            measured = field_compare.describe(subset + field_compare.spans(subset), METRICS, draws=0)
            result[instrument+'-'+group] = {metric: stats['mae'][1] for metric, stats in measured.items()}
    first, second = field_compare.index(before), field_compare.index(candidate)
    low = [unit for unit in first if unit[1] < 56]
    if any(first[key]['synth'] != second[key]['synth'] for key in low):
        raise ValueError('Bass PCM changed')
    result['low_equal'] = len(low)
    result['n'] = len(first)
    return result


def performances(before, candidate):
    a, b = before['rows'], candidate['rows']
    pairs = list(zip(a, b, strict=True))
    if len(pairs) != 402 or any((x['id'], x['real'], x['midi']) != (y['id'], y['real'], y['midi'])
                                for x, y in pairs):
        raise ValueError('Unpaired performances')
    result = dict(changed=sum(x['synth'] != y['synth'] for x, y in pairs),
                  flags=sum(x['flags'] != y['flags'] for x, y in pairs))
    for group in ('NO', 'ST', 'RE', 'chord'):
        table = candidate['summary'][group]
        result[group] = {metric: table['all'][metric]['mae'] for metric in MAPS if metric in table['all']}
        result[group]['n'] = table['n']
    return result


def inspect(folder, name, split):
    f = 'results.json' if split == 'maps' else 'field.json'
    test = folder/name/'formal'/split/f
    if not test.exists():
        return None
    source = folder/'base'/'formal'/split/f
    report = read(test)
    if field.sha(folder/name/'v.dll') != report['engine']:
        raise ValueError(f'Different engine for {test}')
    compare = performances if split == 'maps' else isolated
    return dict(sha=field.sha(test), **compare(read(source), report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('names', nargs='+')
    args = parser.parse_args()
    with args.output.open('x', encoding='utf8', newline='\n') as out:
        for name in args.names:
            row = dict(id=name, **{key: inspect(args.folder, name, key) for key in ['dev', 'b1', 'maps']})
            if not row['dev'] or not row['b1']:
                raise ValueError(f'Missing measurements for {name}')
            print(json.dumps(row, allow_nan=False, separators=(',', ':')), file=out)


if __name__ == '__main__':
    main()
