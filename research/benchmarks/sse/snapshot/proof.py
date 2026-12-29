from source import *
import tempfile
from concurrent.futures import ThreadPoolExecutor
def integrity():
    by={}
    for label in labels:
        p=HERE/label
        m=json.loads((p/'manifest.json').read_bytes())
        if variant.files(p/'tree/engine')!=m['engine'] or variant.files(p/'obj/Release')!=m['bins']: raise ValueError(label)
        for f,h in m['sources'].items():
            if ledger.digest(p/f if (p/f).exists() else HERE/f)!=h: raise ValueError(f)
        by[label]=ledger.digest(p/'manifest.json')
    by['proof.py']=ledger.digest(HERE/'proof.py')
    by['fb']=ledger.digest(fb.__file__)
    return by
def state(case):
    mode,rate,flush=case
    ref=None
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        a,b=Path(tmp)/'a.bin',Path(tmp)/'b.bin'
        for block in [0,1,7,8,31,64]:
            for label in labels:
                exe=HERE/label/'obj/Release'/f'{mode}.exe'
                out=sp.check_output([exe,str(rate),str(block),str(flush),a,b])
                n,c,k,z=map(int,out.split())
                data=a.read_bytes(),b.read_bytes(),out
                if c!=12 or not data[0] or len(data[1])!=384*n: raise ValueError(case)
                if ref is None: ref=data
                if data!=ref: raise ValueError((case,block,label))
        print(case,'ok',flush=True)
        return dict(case=case,state=ledger.digest(a),output=ledger.digest(b),frames=n,snapshots=c,key=k,bank=z)
def narrow(tmp):
    data=[]
    seen={}
    for case in fb.cases():
        for l in labels:
            f=tmp/'s.bin'
            sp.run([HERE/l/'obj/Release/sse_full.exe',*map(str,case),'2','0',f,tmp/'x'],check=True,stdout=sp.DEVNULL)
            digest=ledger.digest(f)
            if f.stat().st_size!=8*(6144+(2112 if case[2] else 0)) or seen.setdefault((case[0],case[2]),digest)!=digest: raise ValueError(case)
        data.append(dict(case=case,pcm=digest))
    edges=[]
    for rate in [44100,48000,96000]:
        for block in range(6):
            for l in labels:
                f,g=tmp/'e.bin',tmp/'t.bin'
                out=sp.check_output([HERE/l/'obj/Release/narrow_edges.exe',str(rate),str(block),f,g])
                dig=ledger.digest(f)
                if f.stat().st_size!=11008*32 or seen.setdefault(rate,dig)!=dig: raise ValueError(rate)
                if seen.setdefault((rate,block),(out,ledger.digest(g)))!=(out,ledger.digest(g)): raise ValueError(block)
            edges.append(dict(rate=rate,block=block,signal=dig,tape=ledger.digest(g)))
    return dict(full=data,edges=edges)
def pair(label):
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        trees=dict(base=HERE/'base',candidate=HERE/label)
        return dict(outputs=fb.proof(trees,Path(tmp)),edges=fb.edges(trees,Path(tmp),False))
if __name__=='__main__':
    initial=integrity()
    with ThreadPoolExecutor(2) as pool:
        a,b=pool.map(pair,labels[1:])
        if a!=b: raise ValueError('difference between pairs')
        ledger.write_new(HERE/'attacks.json',dict(inputs=initial,**a))
        states=list(pool.map(state,[(m,r,f) for m in ['state','sse_state'] for r in [44100,48000,50003,96000] for f in [0,1]]))
    if initial!=integrity(): raise ValueError('changed inputs')
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        sse=narrow(Path(tmp))
    if initial!=integrity(): raise ValueError('changed inputs')
    ledger.write_new(HERE/'proof.json',dict(inputs=initial,sse=sse,attacks=ledger.digest(HERE/'attacks.json'),states=states))
