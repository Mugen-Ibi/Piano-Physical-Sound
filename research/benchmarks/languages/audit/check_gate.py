"""Independent integer check of the frozen A02 gate, raw records vs report."""
from collections import defaultdict
from pathlib import Path
from array import array
from json import loads
import sys

if not __debug__ or sys.byteorder != 'little':
    raise SystemExit("Run with assertions enabled on a little-endian host")
if len(sys.argv) != 2:
    raise SystemExit("Usage: python check_gate.py path/to/run")
folder = Path(sys.argv[1])
report = loads((folder / 'result.json').read_text(encoding='utf-8'))
raw = folder / 'timed'
assert not report['measurement']['pilot'] and sys.byteorder == 'little'
freq = set()
ticks, cycles, pooled = (defaultdict(list), defaultdict(list), defaultdict(lambda: array('Q')))
count = 0
with (raw / 'ticks.bin').open('rb') as data, (raw / 'runs.ndjson').open(encoding='utf-8') as meta:
    for line in meta:
        row = loads(line)
        case, label = (row['case'], row['variant'])
        key = (case, label)
        summary = report['cases'][case]
        assert len(ticks[key]) == row['round'] and row['new'] == 0 and (row['sha256'] == summary['sha256'])
        count += row['floats']
        freq.add(row['frequency'])
        sub = array('Q')
        sub.fromfile(data, summary['blocks_per_round'])
        pooled[key].extend(sub)
        ticks[key].append(sum(sub))
        cycles[key].append(row['cycles'])
    assert not data.read()
hz, = freq
assert count == report['verified_timed_float32'] == 2449883136
assert sum(map(len, ticks.values())) == 2328
assert sum(map(len, pooled.values())) == 15360000
tail, misses = ({}, {})
for key, samples in pooled.items():
    case, label = key
    s = report['cases'][case]
    n = len(samples)
    assert n == s['blocks_per_round'] * s['rounds']
    tail[key] = sorted(samples)[(99 * n - 1) // 100]
    misses[key] = sum((x * s['hz'] > s['frames'] * hz for x in samples))
    columns = dict(zip(report['columns'], s['rows'][label], strict=True))
    assert abs(tail[key] * 1000000.0 / hz - columns['p99_us']) < 1e-06
    assert misses[key] == columns['misses']



def check(case, label, control, pair):
    a, b = ((case, label), (case, control))
    wins = sum((5 * x <= 4 * y and 5 * c <= 4 * d for x, y, c, d in zip(ticks[a], ticks[b], cycles[a], cycles[b], strict=True)))
    n = len(ticks[a])
    passed = 5 * wins >= 4 * n and tail[a] <= tail[b] and (misses[a] <= misses[b])
    assert pair[-3:] == [wins, n, passed], (case, label, control, wins, n, passed, pair)
    return passed


primary = {}
extra = 0
for case, s in report['cases'].items():
    for label, comparisons in s['paired'].items():
        primary[case, label] = all([check(case, label, ref, pair) for ref, pair in comparisons.items()])
    for label, pair in s.get('paired_native_clang', {}).items():
        check(case, label, 'A0-cl', pair)
        extra += 1
for label, decision in report['decisions'].items():
    scope, compiler = label.split('/')
    fail = []
    for case in report['gate']['primary'][scope]:
        mode = report['cases'][case]['mode']
        candidate = label if mode == 'p' else mode.upper() + '/' + compiler
        if not primary[case, candidate]:
            fail.append(case)
    assert fail == decision['failed'] and (not fail) == decision['passed']
print('Independent integer gate OK', hz, 'Hz', count, 'floats', len(primary), 'case/candidates', extra, 'vs A0-cl', len(report['decisions']), 'decisions')
