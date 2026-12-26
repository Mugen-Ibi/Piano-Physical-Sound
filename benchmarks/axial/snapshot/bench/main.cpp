#include <atelier/piano.h>
#include <Windows.h>
#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstdio>
#include <cstring>
#include <vector>
using tick=long long;
static tick wall(bool measure) {
    LARGE_INTEGER v{};
    if (measure && !QueryPerformanceCounter(&v)) std::abort();
    return v.QuadPart;
}
int main(int argc,char**argv) {
    if (argc!=12) return 2;
    const int rate=atoi(argv[1]), block=atoi(argv[2]), lowest=atoi(argv[3]), keys=atoi(argv[4]),
              repeat=atoi(argv[5]), narrow=atoi(argv[6]), length=atoi(argv[7]), count=atoi(argv[8]);
    const bool measure=strcmp(argv[9],"timed")==0;
    if (rate<44100 || rate>96000 || block<1 || block>192 || lowest<21 || keys<1 || lowest+keys>109 ||
        repeat<0 || repeat>2 || length<block || length>rate*10 || length%block || count<1 || count>128 ||
        (!measure && strcmp(argv[9],"verify"))) return 3;
    auto backend=narrow?piano::Backend::SSE2:piano::Backend::AVX2;
    if (!piano::available(backend)) return 77;
    piano::Piano model(rate,backend);
    if (model.diagnostics().backend!=backend) return 4;
    const int lead=repeat?2112:0, n=length/block;
    std::vector<float> signal(2*(lead+length)),prev(signal.size());
    std::vector<tick> rows((n+1)*count);
    LARGE_INTEGER hz{};
    if (measure && !QueryPerformanceFrequency(&hz)) return 5;
    for (int t=0;t<count;++t) {
        if (t) {
            model.reset();
            model.control(67,0);
            std::fill(signal.begin(),signal.end(),0.f);
        }
        auto press=[&](int velocity) {
            for(int i=0;i<keys;++i) {
                int key=lowest+i*37%keys;
                if(velocity) model.noteOn(key,velocity);
                else model.noteOff(key);
            }
        };
        if (repeat) {
            press(82);
            model.render(signal.data(),1152);
            press(0);
            model.render(signal.data()+2304,960);
            if (repeat==2) model.control(67,90);
        }
        auto *row=rows.data()+(n+1)*t;
        auto start=wall(measure);
        press(repeat==2?116:82);
        auto end=wall(measure);
        row[0]=end-start;
        for(int i=0;i<n;++i) {
            auto begin=i==0?end:wall(measure);
            model.render(signal.data()+2*(lead+i*block),block);
            row[i+1]=wall(measure)-begin;
        }
        if (!t) prev=signal;
        else if (memcmp(prev.data(),signal.data(),signal.size()*4)) return 6;
    }
    for(float x:signal) if(!std::isfinite(x)||std::abs(x)>.991f) return 7;
    FILE *f{};
    if (fopen_s(&f,argv[10],"wb")||fwrite(signal.data(),4,signal.size(),f)!=signal.size()||fclose(f)) return 8;
    if(measure && (fopen_s(&f,argv[11],"wb")||fwrite(rows.data(),8,rows.size(),f)!=rows.size()||fclose(f))) return 9;
    printf("%lld\n",hz.QuadPart);
}
