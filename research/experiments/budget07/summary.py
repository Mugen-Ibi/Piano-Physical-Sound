"""Summarize complete paired trials. Keep every callback including interruptions."""
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np


def rounded(x):
    return round(float(x), 3)


def summary(rows, mask, rate):
    subset = rows[mask]
    c = np.stack([subset['cycles0'], subset['cycles1']])
    t = np.stack([subset['ticks0'], subset['ticks1']]) * 1.e6 / subset['hz']
    pairs = np.unique(subset['pair'])
    ratio, orders = [], []
    for pair in pairs:
        m = subset['pair'] == pair
        costs = np.mean(c[:, m], axis=1)
        ratio.append(rounded(100*(costs[1]/costs[0]-1)))
        orders.append(subset['first_api'][m][0])
    result = dict(n=len(subset), mean_cycle_delta_pct=ratio, paired_median_pct=rounded(np.median(ratio)),
                  by_first_pct=[rounded(np.median(np.array(ratio)[np.array(orders) == j])) for j in (0,1)])
    for index, name in enumerate(('base', 'trial')):
        us = t[index]
        top = int(np.argmax(us))
        result[name] = dict(mean_cycles=rounded(np.mean(c[index])), median_cycles=rounded(np.median(c[index])),
                            mean_us=rounded(us.mean()), median_us=rounded(np.median(us)),
                            p99_us=rounded(np.percentile(us, 99)), late=int((us > 64e6/rate).sum()),
                            peak_us=rounded(us[top]), peak_cycles=int(c[index, top]),
                            peak_pair=int(subset['pair'][top]), peak_i=int(subset['i'][top]))
    return result


def main(source, target):
    rows = np.genfromtxt(source, delimiter=',', names=True, dtype=np.int64)
    result = dict(csv_sha256=sha256(source.read_bytes()).hexdigest(), cases=[])
    for rate, first, keys, kind in sorted(set(zip(*[rows[k] for k in ('rate','first','keys','kind')]))):
        r = rows[(rows['rate'] == rate) & (rows['first'] == first) &
                 (rows['keys'] == keys) & (rows['kind'] == kind)]
        pairs, blocks = int(r["pair"].max()+1), int(r["i"].max()+1)
        if (pairs % 2 or not np.array_equal(r["pair"], np.repeat(np.arange(pairs), blocks))
                or not np.array_equal(r["i"], np.tile(np.arange(blocks), pairs))
                or not np.array_equal(r["first_api"], (r["pair"] + r[0]["first_api"]) % 2)):
            raise ValueError("Incomplete pairs or unexpected trial order")
        phase = r['i'] % 64
        row = dict(rate=int(rate), keys=int(keys), first=int(first), kind=int(kind),
                   all=summary(r, phase >= 0, rate))
        if kind:
            for name, select in [('strike', phase == 0), ('post1', phase == 1), ('post2', phase == 2),
                                 ('late_phase', phase > 16)]:
                row[name] = summary(r, select, rate)
        print(rate, keys, kind, row['all']['paired_median_pct'], row['all']['base']['late'],
              row['all']['trial']['late'], row.get('strike',row['all'])['paired_median_pct'],
              row.get('post1',row['all'])['paired_median_pct'])
        result['cases'].append(row)
    target.write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')


if __name__ == '__main__':
    main(*map(Path, sys.argv[1:]))
