"""Check exact handoff, reaction traces, gates, windows and matched contrasts."""
from pathlib import Path
from itertools import product
import csv, gzip, hashlib, io, json, os, sys

import numpy as np

here = Path(__file__).resolve().parent
root = next(p for p in here.parents if (p/"research/experiments/coupled/probe.cpp").is_file())
sys.path.insert(0, str(root))
from research.experiments.coupled import analyze as analysis

if not __debug__:
    raise RuntimeError("assertions required")

labels = ("A1", "B1", "A3", "B3")
keys = "key ms rail oldVel oldSoft vel soft".split()
paired = [*keys, *analysis.CONTROL, "S", "oldY", "oldPedal", "y", "xh", "window", "strings", "w0", "w1", "w2"]
scales = "hammer_error wire_error felt_error work_error step rise".split()
pairs = [(127,0,1,0),(127,0,1,1),(127,0,8,.5),(127,0,127,1),(127,1,1,0),(1,1,127,0)]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git_object(kind, data):
    return hashlib.sha1(kind+b" "+str(len(data)).encode()+b"\0"+data).digest()


def tree(p):
    entries = sorted(p.iterdir(), key=lambda i: i.name+('/' if i.is_dir() else ''))
    body = b''.join((b"40000 " if i.is_dir() else b"100644 ")+i.name.encode()+b"\0"+
                    (tree(i) if i.is_dir() else git_object(b'blob',i.read_bytes())) for i in entries)
    return git_object(b'tree', body)


def inputs():
    dyn = Path(os.getenv('R38_DYNAMIC', root/'artifacts/rd07/r38/dynamic'))
    source = json.loads((dyn/'build.json').read_bytes())
    assert source['source']['commit'] == analysis.trial.BASE
    assert source['code'] == analysis.trial.inputs()
    assert tree(dyn/'tree/engine').hex() == source['source']['engine_tree'] == '5e98c1c22fea769257dbd9036200c55bd7a2d92c'
    return dict(base=source['source'], code=source['code'], analysis=digest(Path(analysis.__file__).read_bytes()),
                local={n:digest((here/n).read_bytes()) for n in ('plan.md','supplement.md','adapt.py','CMakeLists.txt','return.cpp','check.py')})


def validate(r, wave):
    assert np.isfinite(wave).all() and np.isfinite(list(r.values())).all()
    dt = r['dt']
    assert dt == float(np.float32(1/44100)) and r['rate']==44100 and r['bright']==1
    assert r['frames']==len(wave)==4410 and r['window']==2205
    f = np.flatnonzero(wave > 0)
    assert len(f)==r['count'] and (f[0],f[-1])==(r['first'],r['last'])
    assert r['contacts']==1+np.count_nonzero(np.diff(f)>1)
    assert wave.min()>=0 and wave.max()==r['force']<=950 and np.count_nonzero(wave>=950)==r['limited']
    assert 0<r['min_cs']<=r['max_cs'] and 1<=r['iterations']<=12 and 0<r['minDecay']<=1
    assert abs(sum(r[k] for k in ('w0','w1','w2'))-r['strings'])<1e-6
    if r['soft']==1 and r['strings']>1:
        assert r['w0']==0
    h = .5*r['mass']*r['speed']**2
    e = r['initial']
    assert r['S']>=0 and h>0 and abs(h+r['S']-e)<=1e-14
    assert abs(wave.sum()*dt-r['impulse'])<=1e-11
    assert abs(r['impulse']/(r['mass']*r['speed'])-1-r['bounce'])<=1e-10
    r['wire_loss'] = r['wire_work'] - r['wire'] + r['S']/e
    r['felt_loss'] = r['felt_work'] - r['potential']
    r['closure'] = abs(r['wire_loss']+r['felt_loss']+r['total']-1)
    assert abs(r['wire']+r['potential']+r['bounce']**2*h/e-r['total'])<=1e-10
    assert abs(r['wire_work']+r['felt_work']-r['hammer_work'])<=1e-10 and r['closure']<=1e-10
    r['S_H']=r['S']/h
    r['projectionShift']=abs(r['oldY']-r['y'])
    r['floatLaunchError']=abs(r['xh']-r['y'])
    r['hammerJ']=r['hammer_work']*e
    r['wireJ']=r['wire_work']*e
    r['wh_H']=r['hammerJ']/h
    r['balance_H']=abs(r['wh_H']+r['bounce']**2-1)
    r['closure_H']=r['closure']*e/h
    for k in scales:
        r[k+'_H']=r[k]*e/h
    r['overlap']=int(r['last']>=r['onset']>=0)
    r['postRetire']=int(r['retire']>=0 and max(r['last'],r['lastComp'])>r['retire'])
    r['negativeNet']=int(r['hammer_work']<0)
    r['negativeWire']=int(r['wire_work']<0)
    r['positiveThenReturn']=int(r['gapPos']>0 and r['bounce']>0)
    r['returnNeg']=int(any(r['speed']-a*dt/r['mass']<0 for a in np.cumsum(wave)[f[:-1][np.diff(f)>1]]))
    for t in (25,50,100):
        n=int(np.float32(t/1000)/np.float32(dt))
        assert abs(r['v'+str(t)]-r['speed']+wave[:n].sum()*dt/r['mass'])<1e-10
        r['late'+str(t)]=int(f[-1]>=n)
        r['compress'+str(t)]=int(r['lastComp']>=n)
        r['lateFirst'+str(t)]=int(f[0]>=n)
        r['windowForce'+str(t)]=int(wave[n-1]>0)


def summary(rows):
    def location(row):
        return [row[k] for k in keys]
    fields = list(rows[0])
    metrics = {k:analysis.stats([r[k] for r in rows]) for k in fields}
    extremes = {k:location(max(rows,key=lambda r:r[k])) for k in fields}
    counts = {k:sum(r[k]>0 for r in rows) for k in fields}
    violations = {k:sum(r[k]>g for r in rows) for k,g in analysis.GATES.items()}
    return dict(n=len(rows),exhausted=sum(r['iterations']==12 for r in rows),stats=metrics,max_at=extremes,positive=counts,violations=violations,
                failed=sum(any(r[k]>g for k,g in analysis.GATES.items()) for r in rows),
                multiple=sum(r['contacts']>1 for r in rows), never_retired=sum(r['retire']<0 for r in rows),
                retired_by_50=sum(0<=r['retire']<2205 for r in rows), negative_steps=sum(r['negativeJ']<0 for r in rows),
                H_exceed=sum(any(r[k+'_H']>analysis.GATES[k] for k in scales) for r in rows))


def read(name, folder):
    def data(file):
        if folder:
            return (folder/name/file).read_bytes()
        return gzip.decompress((here/(name+'.'+file+'.gz')).read_bytes())
    raw, forces = data('results.csv'),data('forces.f64')
    rows = csv.DictReader(io.StringIO(raw.decode()))
    waves = np.frombuffer(forces,dtype='<f8').reshape(3168,4410)
    grid = product(analysis.trial.NOTES,(50,73,137,311),(1,float(np.float32(.45)),0),pairs,labels)
    sets = {lab:[] for lab in labels}
    for row,wave,(key,ms,rail,pair,lab) in zip(rows,waves,grid,strict=True):
        assert row.pop('label')==lab
        r={k:float(v) for k,v in row.items()}
        assert tuple(r[k] for k in keys)==(key,ms,rail,*pair)
        validate(r,wave)
        if lab==labels[0]:
            control=[r[k] for k in paired]
        assert [r[k] for k in paired]==control
        sets[lab].append(r)
    return sets,dict(csv=digest(raw),forces=digest(forces))


def check(folder=None):
    result=dict(inputs=inputs(),gates=analysis.GATES,keys=keys)
    shift={}
    for name in ('main','retained'):
        datasets,hashes=read(name,folder)
        result[name]=dict(hashes=hashes)
        if name=='main':
            main=datasets
        for lab,rows in datasets.items():
            result[name][lab]=dict(all=summary(rows), dominant=summary([r for r in rows if r['S_H']>1]))
            if name=='retained':
                differences=[]
                for r,b in zip(rows,main[lab],strict=True):
                    assert all(r[k]==b[k] for k in paired)
                    if r['rail']==1 or r['key']>=89:
                        assert r==b
                    if r['overlap']:
                        differences.append({k:abs(r[k]-b[k]) for k in ('impulse','bounce','force','wireJ')})
                shift[lab]={k:analysis.stats([r[k] for r in differences]) for k in differences[0]}
    result['absolute_changes_under_load']=shift
    return json.dumps(result,indent=1,sort_keys=True,allow_nan=False)+'\n'


if __name__=='__main__':
    result=check(Path(sys.argv[1]) if len(sys.argv)>1 else None)
    if len(sys.argv)>2:
        with Path(sys.argv[2]).open('x',encoding='utf8',newline='\n') as f:
            f.write(result)
    else:
        assert (here/'summary.json').read_text()==result
        print('Verified main and retained, 6336 traces')
