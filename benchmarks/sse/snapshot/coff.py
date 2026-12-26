"""Hash the raw x64 COFF code sections prior to relocation."""
from pathlib import Path
import struct,hashlib,json
here=Path(__file__).resolve().parent
asm=json.loads((here/'asm.json').read_bytes())
result={}
for l in ('base','lean','shared'):
    result[l]={}
    for mode in ('core','wide'):
        b=(here/l/f'obj/core/atelier_{mode}.dir/Release/strings.obj').read_bytes()
        if struct.unpack_from('<H',b)[0]!=0x8664: raise ValueError('x64')
        n=struct.unpack_from('<H',b,2)[0]
        start=20+struct.unpack_from('<H',b,16)[0]
        code=[]
        for i in range(n):
            offset=start+40*i
            length,pos=struct.unpack_from('<II',b,offset+16)
            flags=struct.unpack_from('<I',b,offset+36)[0]
            if flags&0x20: code.append(b[pos:pos+length])
        if sum(map(len,code))!=asm[l][mode]['code_bytes']: raise ValueError('length')
        result[l][mode]=hashlib.sha256(b''.join(struct.pack('<I',len(c))+c for c in code)).hexdigest()
if len({r['wide'] for r in result.values()})!=1: raise ValueError('wide')
print(json.dumps(result,indent=1))
