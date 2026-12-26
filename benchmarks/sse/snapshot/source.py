from pathlib import Path
import sys, subprocess as sp, json, shutil, re, ast
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'benchmarks/attack')]
from replay import record_model,variant,ledger,fb
labels=('base','lean','shared')
def put(path,s):
    path.write_text(s,encoding='utf8',newline='\n')
def build(label):
    p=HERE/label
    p.mkdir()
    engine=p/'tree/engine'
    rev=variant.checkout('343395634626770e59993156249754617a36f763',p/'tree')
    wire='physics/strings.cpp'
    src=(engine/wire).read_text(encoding='utf8')
    edits=[]
    if label!='base':
        section=src[src.index('        auto rail = Key::Rail::other;'):]
        section=section[:section.index('#endif')+6]
        def edit(a,b): edits.append(variant.Edit(wire,a,b))
        edit(section,section.replace('#ifdef ATELIER_WIDE\n','').removesuffix('\n#endif'))
        if label=='lean':
            old='        if (lanes != 8 || !clear || pedalLoss != 0 || slideLoss != 0) {'
            edit(old,'''        if constexpr (lanes == 4) {
            // Keep the four-lane specialization budget to two extra loops.
            if (!clear || pedalLoss != 0 || slideLoss != 0 || extraLoss != 0)
                render<S, Loss::general>(l, r, frames, lift, bass, longBridge, field);
            else if (!contact)
                render<S, Loss::none>(l, r, frames, lift, bass, longBridge, field);
            else if (contactWeight[0] == 1 && (S == 1 || contactWeight[1] == 1) &&
                     (S < 3 || contactWeight[2] == 1))
                render<S, Loss::none, Blow::uniform>(l, r, frames, lift, bass, longBridge, field);
            else
                render<S, Loss::general>(l, r, frames, lift, bass, longBridge, field);
        } else if (!clear || pedalLoss != 0 || slideLoss != 0) {''')
        else:
            edit('if (lanes != 8 || !clear','if (!clear')
        edit('} else if constexpr (lanes == 8) {\n            if (contact)', '} else {\n            if (contact)')
    put(p/'r39.diff',variant.patch(engine,edits))
    put(p/'first_strings.cpp',record_model((engine/'physics/strings.cpp').read_text(encoding='utf8')))
    src=(ROOT/'tests/first_block.cpp').read_text(encoding='utf8')
    src=src[:src.index('U cycles()')]+'U cycles(){return 0;} U wall(){return 0;}\n'+src[src.index('bool save('):]
    put(p/'untimed.cpp',fb.replace(src,'QueryPerformanceFrequency(&hz);','hz.QuadPart = 1;'))
    put(p/'full_sse.cpp',(p/'untimed.cpp').read_text().replace('piano::Piano model(testRate);','piano::Piano model(testRate, piano::Backend::SSE2);'))
    edge=(ROOT/'tests/first_block_edges.cpp').read_text(encoding='utf8')
    put(p/'edges.cpp',edge)
    put(p/'edge_narrow.cpp',fb.replace(edge,'piano::Piano piano(hz);','piano::Piano piano(hz, piano::Backend::SSE2);'))
    probe=next(n.value.value for n in ast.parse((ROOT/'tools/widebank.py').read_text(encoding='utf8')).body if isinstance(n,ast.Assign) and n.targets[0].id=='PROBE')
    put(p/'state.cpp',probe)
    commands=[['cmake','-S',str(HERE),'-B','obj','-A','x64'],['cmake','--build','obj','--config','Release','--parallel','2']]
    with (p/'build.log').open('wb') as f:
        for cmd in commands: sp.run(cmd,cwd=p,check=True,stdout=f,stderr=sp.STDOUT)
    ledger.write_new(p/'manifest.json',dict(revision=rev,commands=commands,engine=variant.files(engine),bins=variant.files(p/'obj/Release'),sources={x.name:ledger.digest(x) for x in [*p.glob('*.cpp'),*p.glob('*.diff'),HERE/'CMakeLists.txt',HERE/'source.py',HERE/'PLAN.md']}))
    print(label,'built',flush=True)
if __name__=='__main__':
    for label in labels: build(label)
