"""Recalculate the preregistered screening metric without an engine, clock, or extra packages."""
from pathlib import Path
import json,itertools,statistics as st,hashlib,math
D=Path(__file__).resolve().parent/'evidence'
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p): return json.loads(p.read_bytes())
def check(ok):
    if not ok: raise ValueError('inconsistent evidence')
def main():
    for name,sha in read(D.parent/'sha256.json').items(): check(digest(D.parent/name)==sha)
    ready=read(D/'ready.json')
    labels=['base','multi','all']
    scores={l:[] for l in labels[1:]}
    for suite,names in [('screen',['fresh','same','changed']),('band',['low','middle','high'])]:
        p=D/('run-'+suite)
        done,plan,report=[read(p/(f+'.json')) for f in ['done','plan','report']]
        check(report['plan']==plan and report['done']==done)
        check(plan['ready']==digest(D/'ready.json') and done['plan']==digest(p/'plan.json') and done['raw']==digest(p/'raw.jsonl'))
        check(plan['count']==7 and plan['seed']==3401 and len(plan['jobs'])==18)
        raw=iter(map(json.loads,(p/'raw.jsonl').read_bytes().splitlines()))
        grouped={n:{l:[] for l in labels} for n in names}
        for i,j in enumerate(plan['jobs']):
            for l in j['order']:
                r=next(raw)
                check((r['job'],r['label'],r['hz'],r['sha'])==(i,l,10000000,ready['outputs'][j['name']]))
                check(len(r['ticks'])==7 and all(len(row)==193 and min(row)>=0 for row in r['ticks']))
                grouped[j['name']][l].append([row[0]+row[1] for row in r['ticks'][1:]])
        check(next(raw,None) is None)
        for name,by in grouped.items():
            check(sorted(tuple(j['order']) for j in plan['jobs'] if j['name']==name)==sorted(itertools.permutations(labels)))
            out,=[r for r in report['data'] if (r['case'],r['heat'],r['metric'])==(name,'warm','combined')]
            for l,rows in by.items():
                v=sorted(x/10 for row in rows for x in row)
                stats=dict(n=36,median=st.median(v),p95=v[34],p99=v[-1],maximum=v[-1])
                check(stats==out[l]['us'] and sum(x>1e6*32/96000 for x in v)==out[l]['late'])
                pct=None
                if l!='base':
                    changes=[100*(st.median(x)/st.median(y)-1) for x,y in zip(rows,by['base'],strict=True)]
                    check(changes==out[l]['paired_pct'])
                    pct=round(st.median(changes),4)
                    if suite=='screen': scores[l].append(st.median(changes))
                print(name,l,*[round(x,2) for x in stats.values()],out[l]['late'],pct)
    means={k:st.mean(v) for k,v in scores.items()}
    print(means)
    print('STOP' if min(means.values())>=0 else min(means,key=means.get))
if __name__=='__main__': main()
