"""R39 の生データを独立に読む。Python 3.13 標準ライブラリのみ。-O 禁止。"""
import hashlib, json, struct
from collections import defaultdict
from itertools import groupby
from pathlib import Path
from statistics import mean, median

if not __debug__:
    raise SystemExit("assert を有効にしてください")
root = Path(__file__).resolve().parent.parent / 'r39'
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):
    return json.loads(p.read_bytes())
ready = read(root/'ready.json')
assert digest(root/'PLAN.md') == ready['inputs']['artifacts/rd07/r39/PLAN.md']
for build in ready['builds'].values():
    assert digest(root/'bench/obj/Release'/build['file']) == build['sha256']

def metrics(data, hz, rate, block):
    ticks, cycles = zip(*struct.iter_unpack('<QQ', data))
    assert min(ticks) > 0 and min(cycles) > 0
    missed = [t*rate > hz*block for t in ticks]
    run = max((len(list(g)) for k,g in groupby(missed) if k), default=0)
    cut = (3*rate+10*block-1)//(10*block)
    out = dict(miss=sum(missed), firstMiss=int(missed[0]), early=sum(missed[1:18]),
               warmMiss=sum(missed[cut:]), longest=run)
    for key,x in [('t',[t*1e6/hz for t in ticks]),('c',cycles)]:
        out['first'+key] = x[0]
        v = sorted(x[cut:])
        if v:
            i,r = divmod(99*(len(v)-1),100)
            out['avg'+key] = mean(v)
            out['p99'+key] = v[i]+(v[i+1]-v[i])*r/100
            out['rank'+key] = v[(99*len(v)-1)//100]
    return out

def stage(s,seed,labels):
    d=root/('trial-'+s)
    for f,h in read(d/'done.json')['hashes'].items():
        assert digest(d/f)==h
    p=read(d/'plan.json')
    assert (p['seed'],p['stage'],p['ready'])==(seed,s,digest(root/'ready.json'))
    raw=(d/'raw.bin').read_bytes()
    rows=(d/'runs.jsonl').read_text().splitlines()
    assert len(rows)==2*len(p['jobs'])
    sets=defaultdict(list)
    off=calls=0
    for j,job in enumerate(p['jobs']):
        name,other,order=map(job.get,('name','other','order'))
        assert sorted(order)==['base',other]
        if j%2:
            assert p['jobs'][j-1]==dict(name=name,other=other,order=order[::-1])
        _,rate,block,_,n,_=p['cases'][name]
        score=root/'bench'/(name+'.events')
        assert list(map(int,score.read_text().split()[:4]))==[rate,block,n,0]
        pair={}
        for k,label in enumerate(order):
            r=json.loads(rows[2*j+k])
            m=r['meta']
            assert (r['index'],r['offset'],r['label'])==(j,off,label)
            assert (m['backend'],m['playback'],m['hz'])==('sse2',[0,0,0],10000000)
            assert r['score']==digest(score) and r['pcm']==ready['signals'][name]['sse2']
            assert r['binary']==ready['builds']['base' if label=='self' else label]['sha256']
            pair[label]=metrics(raw[off:off+n*16],m['hz'],rate,block)
            off+=(n+1024)*16
            calls+=n
        sets[other,name].append((pair['base'],pair[other],order[0]=='base'))
    assert off==len(raw) and len(sets)==4*len(labels)
    print(s,len(rows),calls)
    scores={}
    for label in labels:
        primary=[]
        for name in ('cold','held','moving','small'):
            pairs=sets[label,name]
            n=len(pairs)
            assert n==((24 if name=='cold' else 6) if s=='screen' else (96 if name=='cold' else 20))
            def change(key,order=None):
                return [100*(b[key]/a[key]-1) for a,b,o in pairs if order is None or o==order]
            def delta(kind):
                return [median(change(kind+k)) for k in 'tc']
            main='first' if name=='cold' else 'avg'
            m=delta(main)
            if name in ('cold','held'): primary+=m
            flags=[]
            if name in ('moving','small') and max(m)>3: flags.append('mean')
            tail=[]
            if name!='cold':
                tail=delta('p99')+delta('rank')
                if min(tail[2:])>10: flags.append('p99')
            def totals(k):
                return [sum(q[i][k] for q in pairs) for i in (0,1)]
            a,b=totals('miss')
            up=sum(y['miss']>x['miss'] for x,y,_ in pairs)
            down=sum(y['miss']<x['miss'] for x,y,_ in pairs)
            if b>a and up>n/2: flags.append('miss')
            key=main+'t'
            fmt=lambda vals:'/'.join(f'{v:+.3f}' for v in vals)
            print(label,name,n,fmt(m),fmt(tail) or '-',f'{a}>{b}',up,down,','.join(flags) or '-',
                  'order',fmt(median(change(key,o)) for o in (True,False)),
                  'slower',sum(x>0 for x in change(key)),
                  'us',fmt(median(q[i][key] for q in pairs) for i in (0,1)),
                  'miss',*(totals(k) for k in ('firstMiss','early','warmMiss')),
                  'maxRun',[max(q[i]['longest'] for q in pairs) for i in (0,1)])
        if label!='self' and max(primary)<0: scores[label]=mean(primary[::2])
    print('scores',scores)
    if s=='screen':
        print('selected',min((l for l in scores if scores[l]-min(scores.values())<1),
                             key=lambda l:ready['builds'][l]['bytes']))
stage('screen',3901,['lean','shared','self'])
stage('shared',3919,['shared','self'])

# ソースと再配置前の COFF セクションを別途点検。AMD64 通常オブジェクト限定。
proof=read(root/'proof.json')
assert digest(root/'proof.json')==ready['inputs']['artifacts/rd07/r39/proof.json']
assert digest(root/'attacks.json')==proof['attacks']

def sections(f):
    b=f.read_bytes()
    arch,n=struct.unpack_from('<HH',b)
    assert arch==0x8664 and struct.unpack_from('<H',b,16)==(0,)
    items=[]
    for i in range(n):
        name,size,start,rel,count,flag=struct.unpack_from('<8s8xIII4xH2xI',b,20+40*i)
        assert count<65535
        items.append((name.rstrip(b'\0').decode(),b[start:start+size] if start else b'',
                      b[rel:rel+10*count],flag))
    return items

for l in ('base','lean','shared'):
    folder=root/l
    assert digest(folder/'manifest.json')==proof['inputs'][l]
    manifest=read(folder/'manifest.json')
    assert manifest['revision']['commit']=='343395634626770e59993156249754617a36f763'
    hashes=manifest['engine']
    for name,h in hashes.items():
        assert digest(folder/'tree/engine'/name)==h
    narrow,wide=[sections(folder/f'obj/core/atelier_{w}.dir/Release/strings.obj')
                 for w in ('core','wide')]
    if l=='base': ref,src=wide,hashes
    assert hashes.keys()==src.keys() and len(ref)==len(wide)
    assert all(x[2]==y[2] for x,y in zip(ref,wide))
    assert [x for x in wide if x[3]&32]==[x for x in ref if x[3]&32]
    print(l,'SSE2 AVX2 bytes',*(sum(len(x[1]) for x in v if x[3]&32) for v in (narrow,wide)),
          'diff',[k for k in hashes if hashes[k]!=src[k]],'objDiff',[x[0] for x,y in zip(ref,wide) if x!=y])
