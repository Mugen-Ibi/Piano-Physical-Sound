"""Summarize octaves and wider intervals. Positive means upper sharp."""
import argparse
import csv
from collections import defaultdict
from math import cos, pi, log2
from pathlib import Path
from statistics import median

PAIRS = ((12, 2, 1), (12, 4, 2), (12, 6, 3), (12, 8, 4), (19, 3, 1), (24, 4, 1))
RANGES = [(33,44), (45,50), (51,54), (55,60), (61,68), (69,76)]


def shift(k):
    return -.5 * (1+cos(pi*(k-57)/12)) if abs(k-57)<12 else 0.


def measure(path, mode='peak', include_extra=False, *, last=76):
    partials = {}
    with path.open(newline='') as f:
        for row in csv.DictReader(f):
            key = (row['group'], *(int(row[t]) for t in ('key','v','win','n')))
            if int(row['ok']):
                partials[key] = (float(row[mode]), float(row['relative']))
    for (group, k, v, w, partial), (lower, rlo) in partials.items():
        if k>last or (not include_extra and group=='model' and v not in (45,78,100)):
            continue
        for gap, n, p in PAIRS:
            if n!=partial or (group,k+gap,v,w,p) not in partials:
                continue
            upper, rhi = partials[group,k+gap,v,w,p]
            yield dict(group=group, k=k, v=v, win=w, pair=f'{n}:{p}', gap=gap, lo=lower, hi=upper,
                       rel_lo=rlo, rel_hi=rhi, hz=upper-lower, cents=1200*log2(upper/lower),
                       offset_hz=upper*2**(shift(k+gap)/1200)-lower*2**(shift(k)/1200))


def consolidate(rows):
    values = defaultdict(list)
    for row in rows:
        values[row['group'],row['pair'],row['win'],row['k']].append(row)
    return {key:{stat:median(r[stat] for r in vals) for stat in ('hz','cents','offset_hz','rel_lo','rel_hi')}
            for key, vals in values.items()}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder',type=Path)
    p.add_argument('--mode',choices=['peak','centroid'],default='peak')
    p.add_argument('--model', type=Path)
    a=p.parse_args()
    data=list(measure(a.folder/'references.csv',a.mode))
    data.extend(measure(a.model or a.folder/'model.csv',a.mode))
    results=consolidate(data)
    for low,high in RANGES:
        for gap,m,n in PAIRS:
            for win in (0,1):
                groups=[]
                for name in ('model','BiVib','Plath','Iowa'):
                    vals=[s for (g,p,w,k),s in results.items()
                          if (g,p,w)==(name,f'{m}:{n}',win) and low<=k<=high]
                    if not vals:
                        groups.append('NA')
                        continue
                    groups.append(f'{len(vals)} {median(r["cents"] for r in vals):+.2f}')
                print(low,high,f'{m}:{n}',win,*groups,sep=',')


if __name__=='__main__':
    main()
