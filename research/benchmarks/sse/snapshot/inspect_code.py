from source import *
from collections import Counter
def inspect(label,target):
    obj=HERE/label/f'obj/core/atelier_{target}.dir/Release/strings.obj'
    args=['llvm-objdump','-d','--no-show-raw-insn','--x86-asm-syntax=intel',obj]
    s=sp.check_output(args,text=True)
    put(HERE/label/f'{target}.asm',s)
    headers=sp.check_output(['llvm-objdump','-h',obj],text=True)
    size=sum(int(line.split()[2],16) for line in headers.splitlines() if line.endswith('TEXT'))
    rows=re.findall(r'^\s*[0-9a-f]+:\s+([^\n]+)',s,re.M)
    ops=Counter(r.split()[0] for r in rows)
    align=[i for i,line in enumerate(rows) if line.startswith('vpalignr')]
    stack=[i for i,line in enumerate(rows) if 'ymm' in line and re.search(r'\[(?:rsp|rbp)\b',line)]
    near=[i for i in stack if any(abs(i-j)<=9 for j in align)]
    fused=sum(n for k,n in ops.items() if k.startswith(('vfm','vfnm')))
    avx=sum(n for k,n in ops.items() if k.startswith('v'))
    if not size or not rows or fused or (target=='core' and avx): raise ValueError(obj)
    return dict(sha=ledger.digest(obj),code_bytes=size,instructions=len(rows),avx=avx,fused=fused,align=len(align),perm=ops['vperm2f128'],ymm_stack=len(stack),near_align=len(near),instr_sha=__import__('hashlib').sha256('\n'.join(re.sub(r' <.*','',x) for x in rows).encode()).hexdigest())
if __name__=='__main__':
    result={l:{t:inspect(l,t) for t in ['wide','core']} for l in labels}
    ledger.write_new(HERE/'asm.json',result)
    print(json.dumps(result,indent=1))
