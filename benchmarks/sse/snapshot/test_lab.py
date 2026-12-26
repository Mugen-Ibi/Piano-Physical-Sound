"""Synthetic integer checks, without calling any native binary."""
from formal import *
def test():
    for s in ('screen','lean','shared'):
        jobs=list(schedule(s))
        require(len(jobs)==(126 if s=='screen' else 312),'jobs')
        for a,b in zip(jobs[::2],jobs[1::2],strict=True):
            require(a['name']==b['name'] and a['order']==b['order'][::-1],'order')
        for n in cases:
            for l in (['lean','shared','self'] if s=='screen' else [s,'self']):
                count=sum(j['other']==l and j['name']==n for j in jobs)
                require(count==((24 if n=='cold' else 6) if s=='screen' else (96 if n=='cold' else 20)),'count')
    for c in cases.values():
        hz=10000000
        a=metrics(c,[(10000,100)]*c.blocks,hz)
        b=metrics(c,[(2000,80)]*c.blocks,hz)
        comp=compare([(a,b)]*6)
        require(comp['first_us']['pct']==[-80]*3,'time')
        require(abs(comp['first_cycles']['pct'][1]+20)<.0001,'cycles')
        require(('mean_us' in comp)==(c!=cases['cold']),'warm')
        require(comp['misses']['total']==[6*c.blocks if c.rate==96000 else 0,0],'late')
    print('schedule, intervals, comparison OK')
if __name__=='__main__': test()
