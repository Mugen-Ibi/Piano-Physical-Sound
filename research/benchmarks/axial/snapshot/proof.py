from build import *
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
def pair(label):
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        trees=dict(base=HERE/'base',candidate=HERE/label)
        return dict(outputs=fb.proof(trees,Path(tmp)),edges=fb.edges(trees,Path(tmp),False))
if __name__=='__main__':
    initial=integrity()
    bits={l:int(sp.check_output([HERE/l/'obj/Release/bits.exe'])) for l in labels}
    if set(bits.values())!={1440}: raise ValueError(bits)
    with ThreadPoolExecutor(2) as pool:
        a,b=pool.map(pair,labels[1:])
        if a!=b: raise ValueError('difference between pairs')
        ledger.write_new(HERE/'attacks.json',dict(inputs=initial,bits=bits,**a))
        states=list(pool.map(state,[(m,r,f) for m in ['state','sse_state'] for r in [44100,48000,50003,96000] for f in [0,1]]))
    if initial!=integrity(): raise ValueError('changed inputs')
    ledger.write_new(HERE/'proof.json',dict(inputs=initial,attacks=ledger.digest(HERE/'attacks.json'),states=states))
