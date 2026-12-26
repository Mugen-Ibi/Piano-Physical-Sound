from pathlib import Path
import json,subprocess,re,hashlib
root=Path(__file__).resolve().parent
out={}
for label in ('base','lean','shared'):
 p=root/'bench/obj/Release'/f'capacity_{label}.exe'
 s=subprocess.check_output(['llvm-objdump','-d','--x86-asm-syntax=intel','--no-show-raw-insn',p],text=True)
 rows=re.findall(r'^\s*([0-9a-f]+):[ \t]+(v\w+)[ \t]+[^\n]*ymm',s,re.M)
 positions=[int(a,16) for a,m in rows]
 if label=='base': ref=positions
 out[label]=dict(n=len(rows),first=hex(positions[0]),last=hex(positions[-1]),same_position=sum(a==b for a,b in zip(ref,positions)),same_mod64=sum((a-b)%64==0 for a,b in zip(ref,positions)),mnemonic_sha=hashlib.sha256(' '.join(m for _,m in rows).encode()).hexdigest())
print(json.dumps(out,indent=1))
