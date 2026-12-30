"""Deviation from a stiff-string series inside a single sounding note."""
import argparse
import csv
from collections import defaultdict
from math import log2
from pathlib import Path
from statistics import median

GROUPS = ('Plath', 'Iowa', 'BiVib')
REGISTERS = ((45,56),(57,68),(69,81),(82,88))


def get(path, channel='centroid'):
    data = defaultdict(dict)
    with path.open(newline='') as f:
        for row in csv.DictReader(f):
            if int(row['ok']):
                tag = (row['group'], *(int(row[t]) for t in ('key','v','win')))
                data[tag][int(row['n'])] = float(row[channel])
    return data


def deviation(x, p, anchor):
    share = (p*p-1)/(anchor*anchor-1)
    y = (1-share)*x[1]**2 + share*(x[anchor]/anchor)**2
    return 1200*log2(x[p]/p/y**.5)


def pairs(ref, models, anchor):
    for (group,k,v,win), source in ref.items():
        partials = [source] + [model['model',k,v,win] for model in models]
        if any(not {1,2,3,anchor}.issubset(x) for x in partials):
            continue
        for p in (2,3):
            yield (group,k,v,win,p),[deviation(x,p,anchor) for x in partials]


def condense(raw):
    by_key = defaultdict(list)
    for (group,k,v,win,p), s in raw.items():
        by_key[group,k,win,p].append(s)
        if win==0 and (group,k,v,1,p) in raw:
            delta=[b-a for a,b in zip(s,raw[group,k,v,1,p])]
            by_key[group,k,2,p].append(delta)
    return {key:[median(y) for y in zip(*samples)] for key,samples in by_key.items()}


def stats(data):
    for lo,hi in REGISTERS:
        for g in GROUPS:
            for p in (2,3):
                for win in (0,1,2):
                    rows=[v for (group,k,w,n),v in data.items()
                          if g==group and p==n and win==w and lo<=k<=hi]
                    if not rows:
                        continue
                    vals=list(zip(*rows))
                    centers = [median(x) for x in vals]
                    errors = [sum(abs(a-b) for a,b in zip(vals[0],x))/len(rows) for x in vals[1:]]
                    yield [lo,hi,g,p,win,len(rows)], centers, errors


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('folder',type=Path)
    a.add_argument('alternatives',nargs='*',type=Path)
    args=a.parse_args()
    for channel in ('centroid','peak'):
        ref=get(args.folder/'references.csv',channel)
        models=[get(f/'model.csv',channel) for f in [args.folder]+args.alternatives]
        for anchor in (4,5):
            values=condense(dict(pairs(ref,models,anchor)))
            for label,centers,errors in stats(values):
                print(channel,anchor,*label,*[f'{v:.4f}' for v in centers+errors],sep=',')


if __name__=='__main__':
    main()
