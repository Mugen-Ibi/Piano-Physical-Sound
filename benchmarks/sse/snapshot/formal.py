from prepare import *
from collections import defaultdict
import argparse,math,statistics as st,struct
from stats import rank,dist
def schedule(stage):
    check=stage!='screen'
    rng=random.Random(3919 if check else 3901)
    pairs=[(name,other) for name in cases for other in ([stage,'self'] if check else ['lean','shared','self'])
           for _ in range(((96 if check else 24) if name=='cold' else (20 if check else 6))//2)]
    rng.shuffle(pairs)
    for name,other in pairs:
        order=['base',other]
        rng.shuffle(order)
        for labels_ in [order,order[::-1]]:
            yield dict(name=name,other=other,order=labels_)
def ready():
    data=json.loads((HERE/'ready.json').read_bytes())
    require(data['inputs']==inputs(),'changed instruments')
    return data
def hashes(folder):
    return {f:ledger.digest(folder/f) for f in ['plan.json','raw.bin','runs.jsonl']}
def record(stage,folder):
    data=ready()
    jobs=list(schedule(stage))
    folder.mkdir()
    plan=dict(start=ledger.timestamp(),host=ledger.environment(),stage=stage,seed=3901 if stage=='screen' else 3919,
              jobs=jobs,ready=ledger.digest(HERE/'ready.json'),cases=cases)
    ledger.write_new(folder/'plan.json',plan)
    clocks=set()
    with (folder/'raw.bin').open('xb') as trace,(folder/'runs.jsonl').open('x') as log:
        for i,j in enumerate(jobs):
            n=j['name']
            for l in j['order']:
                offset=trace.tell()
                payload=check_one(data['inputs'],n,l,'capacity')
                meta,samples,pcm=cap.execute(exe(l),'sse2',cases[n],payload,trace)
                clocks.add((meta['hz'],meta['msvc']))
                require(len(clocks)==1 and len(meta.pop('empty'))==EMPTY and len(samples)==cases[n].blocks,'clock')
                digest=sha256(pcm).hexdigest()
                require(digest==data['signals'][n]['sse2'],'PCM')
                print(json.dumps(dict(index=i,label=l,offset=offset,meta=meta,pcm=digest,score=sha256(payload).hexdigest(),
                    binary=data['builds']['base' if l=='self' else l]['sha256'])),file=log,flush=True)
            if (i+1)%10==0: print(i+1,len(jobs),flush=True)
    require(data==ready() and ledger.digest(HERE/'ready.json')==plan['ready'],'changes')
    ledger.write_new(folder/'done.json',dict(end=ledger.timestamp(),hashes=hashes(folder)))
def metrics(c,raw,hz):
    skip=math.ceil(3*c.rate/(10*c.block))
    late=[v[0]*c.rate>hz*c.block for v in raw]
    out=dict(misses=sum(late),first_late=int(late[0]),early_late=sum(late[1:18]),warm_late=sum(late[skip:]))
    for i,unit,scale in [(0,'us',1e6/hz),(1,'cycles',1)]:
        out['first_'+unit]=raw[0][i]*scale
        if skip<len(raw):
            v=sorted(x[i] for x in raw[skip:])
            out['mean_'+unit]=st.mean(v)*scale
            out['p99_'+unit]=rank(v,99)*scale
    return out
def compare(pairs):
    stats={}
    for key in pairs[0][0]:
        x,y=([row[i][key] for row in pairs] for i in [0,1])
        stats[key]=dict(base=dist(x),candidate=dist(y),increase=sum(a<b for a,b in zip(x,y)),decrease=sum(a>b for a,b in zip(x,y)))
        if key.endswith(('_us','_cycles')):
            pct=sorted(100*(b/a-1) for a,b in zip(x,y))
            stats[key]['pct']=[rank(pct,25),st.median(pct),rank(pct,75)]
        else:
            stats[key]['total']=[sum(x),sum(y)]
    return stats
def report(folder):
    data=json.loads((HERE/'ready.json').read_bytes())
    plan=json.loads((folder/'plan.json').read_bytes())
    end=json.loads((folder/'done.json').read_bytes())
    require(hashes(folder)==end['hashes'] and plan['ready']==ledger.digest(HERE/'ready.json') and
            plan['jobs']==list(schedule(plan['stage'])),'invalid inputs')
    by=defaultdict(list)
    clocks=set()
    with (folder/'raw.bin').open('rb') as tr,(folder/'runs.jsonl').open() as log:
        for i,j in enumerate(plan['jobs']):
            n=j['name']
            c=cases[n]
            pair={}
            for l in j['order']:
                row=json.loads(next(log))
                m=row['meta']
                clocks.add((m['hz'],m['msvc']))
                require(len(clocks)==1 and m['backend']=='sse2' and m['playback']==[0,0,0] and m['peak']>0 and
                    row['index']==i and row['label']==l and row['offset']==tr.tell() and row['pcm']==data['signals'][n]['sse2']
                    and row['score']==sha256(encoded(n)).hexdigest() and row['binary']==data['builds']['base' if l=='self' else l]['sha256'],'raw')
                raw=list(struct.iter_unpack('<QQ',tr.read(16*c.blocks)))
                require(len(raw)==c.blocks and len(tr.read(16*EMPTY))==16*EMPTY,'truncated')
                pair[l]=metrics(c,raw,m['hz'])
            by[n,j['other']].append([pair['base'],pair[j['other']]])
        require(not tr.read(1) and not log.read(),'trailing')
    results={n:{l:compare(v) for (k,l),v in by.items() if k==n} for n in cases}
    scores={}
    for l in results['cold']:
        if l=='self': continue
        primary=[results[n][l][key+'_'+u]['pct'][1] for n,key in [('cold','first'),('held','mean')] for u in ['us','cycles']]
        scores[l]=dict(primary=primary,eligible=max(primary)<0,score=st.mean(primary[::2]))
    eligible=[l for l in scores if scores[l]['eligible']]
    pick=min(eligible,key=lambda l:scores[l]['score']) if eligible else None
    if len(eligible)==2 and abs(scores['lean']['score']-scores['shared']['score'])<1: pick='lean'
    ledger.write_new(folder/'report.json',dict(results=results,scores=scores,selected=pick,done=end))
    print(scores,pick)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['record','report'])
    p.add_argument('stage',choices=['screen','lean','shared'])
    p.add_argument('--slot-confirmed',action='store_true')
    a=p.parse_args()
    folder=HERE/('trial-'+a.stage)
    if a.action=='record':
        require(a.slot_confirmed,'reserve CPU slot first')
        if a.stage!='screen': require(json.loads((HERE/'trial-screen/report.json').read_bytes())['selected']==a.stage,'selection')
        record(a.stage,folder)
    else: report(folder)
