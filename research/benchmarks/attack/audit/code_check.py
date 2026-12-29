"""Pass capacity root, requires llvm-objdump. Read only, no rebuild."""
from pathlib import Path
import hashlib,json,re,subprocess,sys
if not __debug__: raise RuntimeError("Do not use -O")
root=Path(sys.argv[1])
def dump(path,*args):
    return subprocess.check_output(["llvm-objdump","-d","--x86-asm-syntax=intel",*args,path],text=True)
def code(lines):
    bs=bytearray()
    ops=[]
    for line in lines.splitlines():
        m=re.match(r"^\s*[a-f0-9]+:\s+((?:[0-9a-f]{2}\s+)+)(\w+)",line)
        if m:
            bs.extend(bytes.fromhex(m[1]))
            ops.append(m[2])
    return bs,ops
for label,v in json.loads((root/"sse-layout1.json").read_bytes())["records"].items():
    exe=root/label/"bin/Release/capacity.exe"
    obj=root/label/"bin/tree/engine/atelier_core.dir/Release/strings.obj"
    for path,name in [(exe,"exe"),(obj,"object")]:
        assert hashlib.sha256(path.read_bytes()).hexdigest()==v[name]
    data=dump(obj,"-r")
    parts=re.split(r"(?m)^0+ <",data)
    for i,record in v["renders"].items():
        symbol="??$render@$0"+str(int(i)-1)+"$0A@"
        section,=[s for s in parts if s.startswith(symbol)]
        src,ops=code(section)
        assert hashlib.sha256(src).hexdigest()==record["object_bytes"]
        assert len(ops)==record["instructions"] and not any(op.startswith("v") for op in ops)
        at=int(record["linked"],16)
        dst,linked_ops=code(dump(exe,f"--start-address={at}",f"--stop-address={at+len(src)}"))
        assert len(dst)==len(src)==record["length"] and ops==linked_ops
        offsets=[int(r,16) for r in re.findall(r"([0-9a-f]+):\s+IMAGE_REL_AMD64_REL32",section)]
        assert len(offsets)==record["relocations"]
        for off in offsets:
            dst[off:off+4]=src[off:off+4]
        assert src==dst
        print(label,i,hex(at),len(ops),len(src),sum(x.startswith("j") for x in ops),sum(x=="call" for x in ops))
