"""Compact paired budget07 timing, split alternating blows by pedal position."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from research.experiments.budget07.summary import summary


def aggregate(path):
    rows = np.genfromtxt(path, delimiter=',', names=True, dtype=np.int64)
    output = dict(source=path.name, sha256=sha256(path.read_bytes()).hexdigest(), cases=[])
    for rate, keys, kind in sorted(set(zip(rows['rate'], rows['keys'], rows['kind']))):
        r = rows[(rows['rate'] == rate) & (rows['keys'] == keys) & (rows['kind'] == kind)]
        pairs, blocks = int(r['pair'].max()+1), int(r['i'].max()+1)
        if (pairs % 2 or not np.array_equal(r['pair'], np.repeat(np.arange(pairs), blocks))
                or not np.array_equal(r['i'], np.tile(np.arange(blocks), pairs))
                or not np.array_equal(r['first_api'], (r['pair'] + r[0]['first_api']) % 2)):
            raise ValueError("Incomplete pairs or unexpected trial order")
        phase = r['i'] % 64
        masks = dict(all=phase >= 0)
        if kind:
            masks.update(strike=phase == 0, post1=phase == 1, post2=phase == 2)
        if kind and rate == 96000:
            masks.update(post3_6=(phase >= 3) & (phase <= 6))
        if kind in (2, 8):
            masks.update(unshifted=r['i'] % 128 == 0, shifted=r['i'] % 128 == 64)
        entry = dict(rate=int(rate), keys=int(keys), kind=int(kind), pairs=pairs, blocks=blocks)
        for name, mask in masks.items():
            result = summary(r, mask, rate)
            item = dict(n=result['n'], delta_pct=result['paired_median_pct'], by_first=result['by_first_pct'])
            for metric in ['median_us', 'late', 'p99_us', 'mean_cycles']:
                item[metric] = [result[v][metric] for v in ('base', 'trial')]
            if name == 'all':
                item.update(peak_us=[result[v]['peak_us'] for v in ('base', 'trial')])
            if name in ('strike', 'all', 'unshifted', 'shifted'):
                print(rate, keys, kind, name, item['median_us'], item['delta_pct'], item['by_first'], item['late'])
                item.update(pairs_pct=result['mean_cycle_delta_pct'])
            entry[name] = item
        output['cases'].append(entry)
    return output


if __name__ == '__main__':
    source, target = map(Path, sys.argv[1:])
    result = aggregate(source)
    cases = result.pop('cases')
    # Preserve a readable row per phase without expanding every numeric array.
    lines = [json.dumps(result)[:-1]+', "cases": [']
    for i, case in enumerate(cases):
        lines.append('  {')
        for j, (key, item) in enumerate(case.items()):
            comma = ',' if j+1<len(case) else ''
            lines.append('    '+json.dumps(key)+': '+json.dumps(item)+comma)
        lines.append('  },' if i+1<len(cases) else '  }')
    lines.append(']}')
    target.write_text('\n'.join(lines)+'\n', encoding='utf8')
