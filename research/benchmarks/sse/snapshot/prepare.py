from proof import *
from hashlib import sha256
import io,random
CAP=ROOT/'benchmarks/capacity'
sys.path.insert(0,str(CAP))
import run as cap
from cases import Case,events
from stats import EMPTY
B=HERE/'bench'
def require(cond,msg):
    if not cond: raise ValueError(msg)
cases={'cold':Case('chord',96000,64,64,96),'held':Case('chord',96000,32,88,3072),
       'moving':Case('moving',48000,64,8,1536),'small':Case('chord',48000,64,64,1536)}
def score(name): return B/(name+'.events')
def encoded(name):
    c=cases[name]
    return cap.encode(c,list(events(c,[])))
def exe(label,mode='capacity'):
    return B/'obj/Release'/f"{mode}_{'base' if label=='self' else label}.exe"
def inputs():
    proof=json.loads((HERE/'proof.json').read_bytes())
    require(proof['inputs']==integrity() and proof['attacks']==ledger.digest(HERE/'attacks.json'),'proof')
    asm=json.loads((HERE/'asm.json').read_bytes())
    for l in labels:
        for t in ('wide','core'):
            require(asm[l][t]['sha']==ledger.digest(HERE/l/f'obj/core/atelier_{t}.dir/Release/strings.obj'),'object')
    require(len({asm[l]['wide']['instr_sha'] for l in labels})==1,'AVX instructions')
    require(ledger.digest(CAP/'capacity.cpp')==ledger.digest(B/'capacity.cpp'),'probe')
    paths=[HERE/f for f in ('PLAN.md','proof.json','asm.json','prepare.py','formal.py')]
    paths+=[CAP/f for f in ('capacity.cpp','run.py','cases.py','stats.py','build.py')]
    paths+=[B/f for f in ('capacity.cpp','CMakeLists.txt','untimed.cpp')]
    paths+=[B/f'obj/{m}.dir/Release/{m}.obj' for m in ['capacity','untimed']]
    paths+=[HERE/l/'obj/core/Release/atelier_core.lib' for l in labels]
    paths+=[exe(l,m) for l in labels for m in ['capacity','untimed']]
    paths+=[score(n) for n in cases]
    return {p.relative_to(ROOT).as_posix():ledger.digest(p) for p in paths}
def check_one(files,name,label,mode):
    data=score(name).read_bytes()
    require(data==encoded(name) and sha256(data).hexdigest()==files[score(name).relative_to(ROOT).as_posix()],'score')
    common=[B/f'obj/{mode}.dir/Release/{mode}.obj',B/f'{mode}.cpp',CAP/'capacity.cpp',CAP/'run.py',CAP/'cases.py',CAP/'stats.py',B/'CMakeLists.txt',HERE/'formal.py',HERE/'prepare.py',exe(label,mode)]
    for p in common: require(ledger.digest(p)==files[p.relative_to(ROOT).as_posix()],str(p))
    return data
def prepare():
    source=(B/'capacity.cpp').read_text(encoding='utf8')
    quiet=source[:source.index('U qpc()')]+'''U qpc(){return 0;}
U cycles(){return 0;}
U cpu(){return 0;}
'''+source[source.index('PROCESS_MEMORY_COUNTERS_EX memory()'):]
    put(B/'untimed.cpp',fb.replace(quiet,'if (!QueryPerformanceFrequency(&hz))\n        return 3;','hz.QuadPart = 1;'))
    for n in cases: score(n).write_bytes(encoded(n))
    cmds=[['cmake','-S','.','-B','obj','-A','x64'],['cmake','--build','obj','--config','Release','--parallel','2']]
    with (B/'build.log').open('w') as f:
        for c in cmds: sp.run(c,cwd=B,stdout=f,stderr=sp.STDOUT,check=True)
    files=inputs()
    signals={}
    for n,c in cases.items():
        signals[n]={}
        for backend in ('sse2','avx2'):
            ref=None
            for l in labels:
                data=check_one(files,n,l,'untimed')
                meta,samples,pcm=cap.execute(exe(l,'untimed'),backend,c,data,io.BytesIO())
                require(meta['hz']==1 and len(samples)==c.blocks and not any(t or v for t,v in samples),'unexpected timer')
                if ref is None: ref=bytes(pcm)
                require(ref==pcm,(n,l,backend))
            signals[n][backend]=sha256(ref).hexdigest()
            print(n,backend,'ok',flush=True)
    require(files==inputs(),'changed')
    ledger.write_new(HERE/'ready.json',dict(inputs=files,signals=signals,commands=cmds,builds={l:ledger.build_identity(exe(l)) for l in labels}))
if __name__=='__main__': prepare()
