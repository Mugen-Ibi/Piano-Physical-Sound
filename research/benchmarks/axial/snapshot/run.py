"""Isolated AVX2 experiment. Only the 'record' action enables clocks."""
from proof import *
import argparse, random, statistics as st, math, array, itertools
from collections import defaultdict
BENCH=HERE/'bench'
def case(rate=96000,block=32,low=21,keys=88,repeat=0,sse=0,length=6144):
    if math.gcd(keys,37)!=1: raise ValueError(keys)
    return [rate,block,low,keys,repeat,sse,length]
cases=dict(fresh=case(),same=case(repeat=1),changed=case(repeat=2),
           low=case(keys=34),middle=case(low=55,keys=23),high=case(low=78,keys=31),
           small=case(keys=8),one=case(block=1,keys=8),cd=case(rate=44100,block=64),
           studio=case(rate=48000,block=64),sse=case(sse=1),long=case(rate=48000,block=64,keys=8,length=240000))
suites=dict(main=list(cases)[:3],bands=list(cases)[3:6],guard=list(cases)[6:11],long=['long'])
def binary(label): return BENCH/f'obj/Release/probe_{label}.exe'
def locked():
    proof=json.loads((HERE/'proof.json').read_bytes())
    if proof['inputs']!=integrity() or proof['attacks']!=ledger.digest(HERE/'attacks.json'): raise ValueError('proof')
    asm=json.loads((HERE/'asm.json').read_bytes())
    for l in labels:
        for target in ['core','wide']:
            if asm[l][target]['sha']!=ledger.digest(HERE/l/f'obj/core/atelier_{target}.dir/Release/strings.obj'): raise ValueError('changed disassembly input')
    return {str(p.relative_to(HERE)):ledger.digest(p) for p in [HERE/'proof.json',HERE/'asm.json',HERE/'run.py',
        BENCH/'CMakeLists.txt',BENCH/'main.cpp',BENCH/'obj/driver.dir/Release/main.obj',
        *(HERE/l/'obj/core/Release/atelier_core.lib' for l in labels),*(binary(l) for l in labels)]}
def execute(label,name,count,timed,temp):
    audio=temp/'signal.bin'
    ticks=temp/'ticks.bin'
    config=cases[name]
    freq=int(sp.check_output([binary(label),*map(str,config),str(count),'timed' if timed else 'verify',audio,ticks]))
    if audio.stat().st_size!=8*(config[6]+(2112 if config[4] else 0)): raise ValueError('size')
    result=dict(sha=ledger.digest(audio),hz=freq)
    if timed:
        n=1+config[6]//config[1]
        a=array.array('q',ticks.read_bytes())
        if len(a)!=count*n or min(a)<0 or freq<=0: raise ValueError('clock')
        result['ticks']=[a[i:i+n].tolist() for i in range(0,len(a),n)]
    elif freq: raise ValueError('unexpected timer')
    return result
def prepare():
    commands=[['cmake','-S','.','-B','obj','-A','x64'],['cmake','--build','obj','--config','Release','--parallel','2']]
    with (BENCH/'build.log').open('w') as log:
        for cmd in commands: sp.run(cmd,cwd=BENCH,stdout=log,stderr=sp.STDOUT,check=True)
    files=locked()
    first=json.loads((HERE/'attacks.json').read_bytes())['outputs']
    expected={row['case'][2]:row['sha256'] for row in first if row['kind']=='full' and row['case'][:2]==[88,32]}
    outputs={}
    with tempfile.TemporaryDirectory(dir=HERE) as folder:
        for name in cases:
            hashes={execute(l,name,2,False,Path(folder))['sha'] for l in labels}
            if len(hashes)!=1: raise ValueError(name)
            outputs[name]=hashes.pop()
            if name in suites['main'] and outputs[name]!=expected[cases[name][4]]: raise ValueError('first_block divergence')
            print(name,'ok',flush=True)
    if files!=locked(): raise ValueError('changed')
    ledger.write_new(HERE/'ready.json',dict(files=files,outputs=outputs,cases=cases,commands=commands,
        builds={l:ledger.build_identity(binary(l)) for l in labels}))
def ready():
    data=json.loads((HERE/'ready.json').read_bytes())
    if data['files']!=locked() or data['cases']!=cases: raise ValueError('changed files')
    return data['outputs']
def schedule(suite,seed,versions,repeats):
    rng=random.Random(seed)
    names=suites[suite][:]
    jobs=[]
    if repeats%len(versions) or repeats%2: raise ValueError('use a multiple of 6 for all variants or 2 for one')
    # Random permutations and exact reversals, Latin rotations for three versions.
    for cycle in range(repeats//(6 if len(versions)==3 else 2)):
        rng.shuffle(names)
        for name in names:
            seq=rng.sample(versions,len(versions))
            for i in range(3 if len(versions)==3 else 1):
                order=seq[i:]+seq[:i]
                jobs.extend([dict(name=name,order=x) for x in (order,order[::-1])])
    return jobs
def power():
    return re.search(rb'[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}',sp.check_output(['powercfg','/getactivescheme'])).group().decode()
def record(args):
    if not args.slot_confirmed: raise ValueError('Explicitly reserved slot required')
    outputs=ready()
    jobs=schedule(args.suite,args.seed,list(labels) if args.variant=='both' else ['base',args.variant],args.repeats)
    dest=directory(args.name)
    dest.mkdir()
    plan=dict(ready=ledger.digest(HERE/'ready.json'),jobs=jobs,start=ledger.timestamp(),power=power(),seed=args.seed,
              count=args.count,host=ledger.environment(),suite=args.suite,repeats=args.repeats,variant=args.variant)
    ledger.write_new(dest/'plan.json',plan)
    clocks=set()
    with tempfile.TemporaryDirectory(dir=dest) as tmp,(dest/'raw.jsonl').open('x') as f:
        for i,job in enumerate(jobs):
            for l in job['order']:
                out=execute(l,job['name'],args.count,True,Path(tmp))
                clocks.add(out['hz'])
                if len(clocks)!=1 or out['sha']!=outputs[job['name']]: raise ValueError('changed clock or output')
                print(json.dumps(dict(job=i,label=l,**out)),file=f,flush=True)
            print(i+1,len(jobs),job['name'],flush=True)
    if ready()!=outputs or power()!=plan['power']: raise ValueError('changed plan or power')
    ledger.write_new(dest/'done.json',dict(end=ledger.timestamp(),plan=ledger.digest(dest/'plan.json'),raw=ledger.digest(dest/'raw.jsonl')))
def directory(name):
    if not re.fullmatch('[a-z0-9_-]+',name): raise ValueError(name)
    return HERE/('run-'+name)
def groups(row,c):
    rate,block,_,_,_,_,length=c
    d=dict(press=row[:1],first=[row[1]],combined=[sum(row[:2])],early=[],transition=[],free=[])
    for i,x in enumerate(row[2:],1):
        p=block*i
        d['early' if p*250<rate else 'free' if p*1000>=rate*52 else 'transition'].append(x)
    return d
def describe(xs):
    s=sorted(xs)
    return dict(n=len(s),median=st.median(s),p95=s[math.ceil(.95*len(s))-1],p99=s[math.ceil(.99*len(s))-1],maximum=max(s))
def report(name):
    dest=directory(name)
    signals=ready()
    end=json.loads((dest/'done.json').read_bytes())
    plan=json.loads((dest/'plan.json').read_bytes())
    if end['raw']!=ledger.digest(dest/'raw.jsonl') or end['plan']!=ledger.digest(dest/'plan.json') or plan['ready']!=ledger.digest(HERE/'ready.json'): raise ValueError('changed')
    rows=iter((dest/'raw.jsonl').read_text().splitlines())
    data=defaultdict(lambda:defaultdict(list))
    clocks=set()
    for i,job in enumerate(plan['jobs']):
        c=cases[job['name']]
        for l in job['order']:
            r=json.loads(next(rows))
            if r['label']!=l or r['job']!=i or r['sha']!=signals[job['name']] or len(r['ticks'])!=plan['count']: raise ValueError('wrong sample')
            clocks.add(r['hz'])
            if len(clocks)!=1 or min(clocks)<=0: raise ValueError('clock')
            for j,row in enumerate(r['ticks']):
                if len(row)!=1+c[6]//c[1] or min(row)<0: raise ValueError('sample shape')
                for k,v in groups(row,c).items():
                    if not v: continue
                    x=data[(job['name'],'warm' if j else 'cold',k)][l]
                    if j<=1: x.append([])
                    x[-1].extend(v)
    if next(rows,None): raise ValueError('extra observations')
    result=[]
    for (case_name,heat,metric),obs in data.items():
        rate,block=cases[case_name][:2]
        values={}
        for l,runs in obs.items():
            pooled=list(itertools.chain.from_iterable(runs))
            values[l]=dict(us=describe([v*1e6/r['hz'] for v in pooled]),late=sum(v*rate>block*r['hz'] for v in pooled))
            if l!='base':
                pairs=[100*(st.median(b)/st.median(a)-1) if st.median(a)>0 else None for a,b in zip(obs['base'],runs,strict=True)]
                valid=[v for v in pairs if v is not None]
                values[l].update(paired_pct=pairs,quartiles=fb.quartiles(valid) if len(valid)>=2 else None,wins=sum(v<0 for v in valid))
        result.append(dict(case=case_name,heat=heat,metric=metric,**values))
    ledger.write_new(dest/'report.json',dict(data=result,plan=plan,done=end))
def main():
    cli=argparse.ArgumentParser()
    sub=cli.add_subparsers(dest='step',required=True)
    sub.add_parser('prepare')
    cmd=sub.add_parser('record')
    cmd.add_argument('name')
    cmd.add_argument('suite',choices=suites)
    cmd.add_argument('--variant',choices=['both','all','multi'],default='both')
    cmd.add_argument('--repeats',type=int,default=6)
    cmd.add_argument('--count',type=int,default=7,choices=range(2,129),metavar='2..128')
    cmd.add_argument('--seed',type=int,default=3401)
    cmd.add_argument('--slot-confirmed',action='store_true')
    sub.add_parser('report').add_argument('name')
    args=cli.parse_args()
    if args.step=='prepare': prepare()
    elif args.step=='record':
        if args.repeats<2: cli.error('at least 2 repeats')
        record(args)
    else: report(args.name)
if __name__=='__main__': main()

