from pathlib import Path
import sys, subprocess as sp, json, shutil, re, ast
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'benchmarks/attack')]
from replay import r31_edits,record_model,variant,ledger,fb
import axial_shift as ax
labels=('base','multi','all')
def put(path,s):
    path.write_text(s,encoding='utf8',newline='\n')
def build(label):
    p=HERE/label
    p.mkdir()
    engine=p/'tree/engine'
    rev=variant.checkout('28792b5',p/'tree')
    put(p/'r31.diff',variant.patch(engine,r31_edits()))
    if variant.files(engine)!=json.loads((HERE/'evidence/base/manifest.json').read_bytes())['engine']: raise ValueError('R31p mismatch')
    edits=[]
    if label!='base':
        sp.run([sys.executable,'-B',HERE/'axial_shift.py',label,'--root',p/'tree'],check=True)
        edits=[variant.Edit('physics/axial.h',ax.ANCHOR,ax.HELPER+ax.ANCHOR),variant.Edit('physics/axial.h',ax.OLD,ax.NEW.replace('USE_SHIFT','true' if label=='all' else '!single'))]
    patch=variant.patch(engine,edits)
    if label!='base' and patch.encode()!=(HERE/f'axial-{label}.patch').read_bytes(): raise ValueError('patch mismatch')
    put(p/'r34.diff',patch)
    put(p/'first_strings.cpp',record_model((engine/'physics/strings.cpp').read_text(encoding='utf8')))
    src=(ROOT/'tests/first_block.cpp').read_text(encoding='utf8')
    src=src[:src.index('U cycles()')]+'U cycles(){return 0;} U wall(){return 0;}\n'+src[src.index('bool save('):]
    put(p/'untimed.cpp',fb.replace(src,'QueryPerformanceFrequency(&hz);','hz.QuadPart = 1;'))
    shutil.copyfile(ROOT/'tests/first_block_edges.cpp',p/'edges.cpp')
    probe=next(n.value.value for n in ast.parse((ROOT/'tools/widebank.py').read_text(encoding='utf8')).body if isinstance(n,ast.Assign) and n.targets[0].id=='PROBE')
    put(p/'state.cpp',probe)
    commands=[['cmake','-S',str(HERE),'-B','obj','-A','x64','-DAXIAL_PATCHED='+('OFF' if label=='base' else 'ON')],['cmake','--build','obj','--config','Release','--parallel','2']]
    with (p/'build.log').open('wb') as f:
        for cmd in commands: sp.run(cmd,cwd=p,check=True,stdout=f,stderr=sp.STDOUT)
    ledger.write_new(p/'manifest.json',dict(revision=rev,commands=commands,engine=variant.files(engine),bins=variant.files(p/'obj/Release'),sources={x.name:ledger.digest(x) for x in [*p.glob('*.cpp'),*p.glob('*.diff'),HERE/'bits.cpp',HERE/'CMakeLists.txt',HERE/'axial_shift.py',HERE/'build.py']}))
    print(label,'built',flush=True)
if __name__=='__main__':
    for label in labels: build(label)
