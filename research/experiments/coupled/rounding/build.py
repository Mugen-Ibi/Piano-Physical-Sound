"""Build isolated probes from a fixed R38c engine tree. Windows x64, MSVC."""
import concurrent.futures as cf
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp

PACK = Path(__file__).resolve().parent
MODELS = ("A1", "B1", "A3", "B3")
WIDTHS = ("avx2", "sse2")


def read(path):
    return path.read_text(encoding="utf8")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf8") as stream:
        stream.write(text)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def change(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)
def build(root, base, instrument, passive, compile_probe=True):
    root.mkdir(parents=True)
    correction = PACK / ("work.inc" if passive else "position.inc")
    target = "correctPosition(pre38+cs38*push, push)" if passive else "correctPosition(pre38+cs38*push)"
    cm='cmake_minimum_required(VERSION 3.24)\nproject(ReviewC LANGUAGES CXX)\n'
    probe=read(instrument/'probe.cpp')
    probe=change(probe,'int main(int argc, char **argv) {','int main(int argc, char **argv) {\n    review_mode = std::atoi(std::getenv("REVIEW_MODE"));')
    if passive:
        probe=change(probe,'double energy = e0;', 'double energy = e0; double addE=0,maxE=0,err=0,amplitude=0; int fixes=0;double velMax=0,lossMax=0,lossTotal=0;')
        probe=change(probe,'++a.active;', '''++a.active;
            addE+=std::max(0.,k.correctionEnergy/e0);
            maxE=std::max(maxE,k.correctionEnergy/e0);
            err=std::max(err,k.initialErr);
            amplitude=std::max(amplitude,k.correctionX);
            fixes+=k.numFix;
            velMax=std::max(velMax,k.correctionV);
            lossMax=std::max(lossMax,k.correctionLoss/e0);
            lossTotal+=k.correctionLoss/e0;''')
        probe=change(probe,'table << \'\\n\';\n}', '''table << "," << addE << "," << maxE << "," << err << "," << amplitude << "," << fixes << "," << velMax << "," << lossMax << "," << lossTotal << '\\n';
}''')
        probe=change(probe,"table << '\\n';\n    for (int rate",'''table << ",added_positive,added_peak,initial_err,correction_x,fixes,vmax,lossmax,losstotal\\n";
    for (int rate''')
    else:
        probe=change(probe,'double energy = e0;', 'double energy = e0; double addE=0,maxE=0,err=0,amplitude=0; int fixes=0;')
        probe=change(probe,'++a.active;', '''++a.active;
            addE+=std::max(0.,k.correctionEnergy/e0);
            maxE=std::max(maxE,k.correctionEnergy/e0);
            err=std::max(err,k.initialErr);
            amplitude=std::max(amplitude,k.correctionX);
            fixes+=k.numFix;''')
        probe=change(probe,'table << \'\\n\';\n}', '''table << "," << addE << "," << maxE << "," << err << "," << amplitude << "," << fixes << '\\n';
}''')
        probe=change(probe,"table << '\\n';\n    for (int rate",'''table << ",added_positive,added_peak,initial_err,correction_x,fixes\\n";
    for (int rate''')
    write(root/'probe.cpp',probe)
    inputs={p.name:sha(p) for p in [instrument/'probe.cpp',base/'audit.json',Path(__file__).resolve(),correction]}
    for m in MODELS:
        engine=base/'engines'/m/'source/engine'
        source=engine/'physics/strings.cpp'
        inputs[m]=sha(source)
        s=read(source)
        s=change(s,'namespace transport {','int review_mode=0;\nnamespace transport {')
        s=change(s,'V x{}, v{}, compliance{};', 'V x{}, v{}, compliance{}, freeX[3]{}, slope[3]{};')
        s=change(s,'r.compliance = add(r.compliance, mul(w, gx));','r.compliance = add(r.compliance, mul(w, gx)); r.freeX[j]=value; r.slope[j]=gx;')
        s=change(s,'    void setTransport() {',read(correction)+'\n    void setTransport() {')
        s=change(s,'strikeX = xh;', 'strikeX = physicalPosition();')
        s=change(s,'ContactSum displacement, response;', 'double pre=0,cs=0;')
        s=change(s,'''            displacement.accumulate(i, mul(normal.x, z.shape), mul(side.x, z.hProjection));
            response.accumulate(i, mul(normal.compliance, z.shape), mul(side.compliance, z.hProjection));
        }
        double pre = sum(displacement), cs = sum(response);''','''            for (int n=0;n<lanes;++n) {
                for (int j=0;j<S;++j) {
                    double p=double(simd::get(z.shape,n))*contactWeight[j];
                    pre+=p*simd::get(normal.freeX[j],n);
                    cs+=p*simd::get(normal.slope[j],n);
                }
                double p=simd::get(z.hProjection,n);
                pre+=p*simd::get(side.freeX[0],n);
                cs+=p*simd::get(side.slope[0],n);
            }
        }''')
        s=change(s,'free38 = strikeX + strikeV * dt - pre;', 'pre38=pre; cs38=cs; free38 = strikeX + strikeV * dt - pre;')
        s=change(s,'gap38 = strikeX - double(sum(y)) - double(bShape) * bx;', f'gap38 = strikeX - {target};')
        write(root/m/'physics/strings.cpp',s)
        for w in WIDTHS:
            spec=f'{m}_{w}'
            cm+=f'add_executable({spec} probe.cpp)\ntarget_include_directories({spec} PRIVATE "{m}" "{engine.as_posix()}" "{engine.as_posix()}/include")\ntarget_compile_features({spec} PRIVATE cxx_std_20)\ntarget_compile_options({spec} PRIVATE /fp:precise /utf-8 /EHsc /permissive-)\n'
            if w=='avx2':cm+=f'target_compile_definitions({spec} PRIVATE ATELIER_WIDE)\ntarget_compile_options({spec} PRIVATE /arch:AVX2)\n'
    write(root/'CMakeLists.txt',cm)
    write(root/'inputs.json',json.dumps(inputs,indent=2))
    if not compile_probe:
        return
    with (root/'build.log').open('w') as log:
        for cmd in (['cmake','-S','.','-B','build','-A','x64'], ['cmake','--build','build','--config','Release','--parallel','2','--','/nr:false']):
            sp.run(cmd,cwd=root,check=True,stdout=log,stderr=sp.STDOUT)

def static(root, base):
    root.mkdir()
    cm='cmake_minimum_required(VERSION 3.24)\nproject(StaticC LANGUAGES CXX)\n'
    for m in ('A1','B1'):
        engine=base/'engines'/m/'source/engine'
        cm+=f'add_executable({m} "{(PACK / "static.cpp").as_posix()}")\ntarget_include_directories({m} PRIVATE "{engine.as_posix()}" "{engine.as_posix()}/include")\ntarget_compile_features({m} PRIVATE cxx_std_20)\ntarget_compile_options({m} PRIVATE /fp:precise /utf-8 /EHsc /permissive- /arch:AVX2)\ntarget_compile_definitions({m} PRIVATE ATELIER_WIDE)\n'
    write(root/'CMakeLists.txt',cm)
    with (root/'build.log').open('w') as log:
        for cmd in (['cmake','-S','.','-B','build','-A','x64'], ['cmake','--build','build','--config','Release','--parallel','2','--','/nr:false']):
            sp.run(cmd,cwd=root,check=True,stdout=log,stderr=sp.STDOUT)
    for m in ('A1','B1'):
        with (root/f'{m}.csv').open('xb') as data:
            sp.run([root/f'build/Release/{m}.exe'],stdout=data,cwd=root,check=True)

def grid(root,base,m,w,mode):
    d=root/str(mode)/m
    d.mkdir(exist_ok=True,parents=True)
    exe=root/'build/Release'/f'{m}_{w}.exe'
    stimulus=base/'probes'/m/'grid.txt'
    files=[d/f'{w}.{ext}' for ext in ('csv','f64')]
    assert not any(f.exists() for f in files)
    sp.run([exe,*files],input=stimulus.read_bytes(),env=dict(os.environ,REVIEW_MODE=str(mode)),check=True,cwd=root)


def rebuild(out, base, instrument):
    out.mkdir(parents=True, exist_ok=False)
    static(out / "static1", base)
    for index in (1, 2):
        root = out / f"grid{index}"
        build(root, base, instrument, index == 2)
        runs = [(m, w, 1) for m in MODELS for w in WIDTHS]
        if index == 1:
            runs.extend((m, "avx2", 0) for m in MODELS)
        with cf.ThreadPoolExecutor(max_workers=2) as pool:
            tasks = [pool.submit(grid, root, base, *args) for args in runs]
            for task in tasks:
                task.result()
