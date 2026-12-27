#include "physics/strings.cpp"
#include <cstdio>
#include <cstdlib>
#include <limits>
#include <vector>
using namespace piano;
using namespace piano::physics;
#ifdef SPLIT59
constexpr bool split=true;
#else
constexpr bool split=false;
#endif
#define CHECK(x) do { if(!(x)){ std::fprintf(stderr,"%s:%d: %s\n",__FILE__,__LINE__,#x); std::exit(7); } } while(0)
static double sq(double x) {return x*x;}
static double potential(const Key& k, double d) {
    if(d<=0) return 0;
    double n=1.+k.felt.power, t=std::pow(950./k.stiffnessN,1./k.felt.power);
    return .001*(k.stiffnessN*std::pow(std::min(1000*d,t),n)/n+950*std::max(0.,1000*d-t));
}

static float advance(Key& k, float damper, int type=0) {
    float f=0,t=0;
    k.contactGain=1;
    auto go = [&]<int S>() {
        if(type==1)
            return k.contact ? k.step<S,true,Key::Loss::blowOnly,true>(damper,f,t)
                             : k.step<S,false,Key::Loss::blowOnly>(damper,f,t);
        if(type==2)
            return k.contact ? k.step<S,true,Key::Loss::none,true>(0,f,t)
                             : k.step<S,false,Key::Loss::none>(0,f,t);
        return k.contact ? k.step<S,true>(damper,f,t) : k.step<S,false>(damper,f,t);
    };
    const float o=k.strings==1 ? go.template operator()<1>() : k.strings==2 ?
        go.template operator()<2>() : go.template operator()<3>();
    CHECK(f>=0 && f<=950 && std::isfinite(o+t+k.across+k.compression+k.xh+k.vh));
    return f;
}
static void counter() {
    Key k{}; k.count=1; k.strings=1; k.contact=20; k.dt=1.f/48000;
    k.contactWeight[0]=1; k.projectionNorm=1;
    k.felt.mass=.004f; k.stiffnessN=500; k.felt.power=2.35f; k.felt.hysteresis=.12f;
    double M=.002, om=2*3.141592653589793*100, w=om*k.dt, P=1./om, I=k.dt/M;
    auto& z=k.g[0];
    simd::set(z.shape,0,float(P)); simd::set(z.impulse,0,float(I));
    simd::set(z.c[0],0,float(std::cos(w))); simd::set(z.s[0],0,float(std::sin(w)));
    auto b=hold59(w,0,I); simd::set(z.fx[0],0,float(b.x)); simd::set(z.fv[0],0,float(b.v));
    simd::set(z.x[0],0,.2f); k.compression=.0002f; k.xh=float(.2*P+k.compression); k.vh=.086f;
    auto energy=[&](){
        double x=simd::get(z.x[0],0), v=simd::get(z.v[0],0);
        return .5*M*(x*x+v*v)+.5*k.felt.mass*sq(k.vh)+potential(k,k.xh-P*x);
    };
    double before=energy(), f=advance(k,.001f);
    double diff=energy()-before;
    std::printf("counter F=%.9g delta_J=%.10g E0=%.10g\n",f,diff,before);
    if(split) CHECK(diff<0); else CHECK(diff>3.5e-6 && diff<3.6e-6);
}
#ifdef SPLIT59
static void guards() {
    for(int i=0;i<6;++i) {
        Key k{}; Damper d{}; k.damperState=&d; k.init(60,48000); k.strike(84,0,1);
        const float nan=std::numeric_limits<float>::quiet_NaN();
        if(i==0) k.felt.mass=0;
        if(i==1) k.felt.power=nan;
        if(i==2) k.compression=nan;
        if(i==3) k.stiffnessN=0;
        if(i==4) k.felt.hysteresis=-.01f;
        if(i==5) k.dt=0;
        CHECK(k.strings==3);
        const auto fail=k.hammer<3,false>();
        CHECK(!std::isfinite(fail));
    }
}
#endif
#include "oracle.h"
#include "fixed.h"
static void turns() {
    for(int rate:{44100,48000,88200,96000}) {
        double growth=0,absolute=0,first=0,peak=0;
        int trials=0,up=0,key=0,index=0,which=0;
        for(int m=21;m<=108;++m) {
            Key k{}; Damper d{}; k.damperState=&d; k.init(m,float(rate)); Bank59 b(k);
            for(size_t i=0;i<b.wave.size();++i) {
                auto &w=b.wave[i];
                auto seed=[&] {
                    k.reset();
                    float x=.2f,v=float(w.ratio()*x);
                    if(w.x) {simd::set(*w.x,w.lane,x); simd::set(*w.v,w.lane,v);}
                    else {k.bx=x; k.bv=v;}
                };
                seed();
                double e=b.energy(k);
                CHECK(e>0 && k.contact==0);
                CHECK(advance(k,0,2)==0);
                double de=b.energy(k)-e;
                ++trials;
                if(de>0) ++up;
                absolute=std::max(absolute,de);
                if(de/e>growth) {
                    growth=de/e; key=m; index=int(i);
                    first=de; which=w.x?1:0;
                }
            }
        }
        std::printf("turn rate=%d tested=%d up=%d peak_rel=%.9g peak_abs=%.9g J_at_rel=%.9g key=%d wave=%d main=%d\n",
                    rate,trials,up,growth,absolute,first,key,index,which);
        if(key) {
            Key k{}; Damper d{}; k.damperState=&d; k.init(key,float(rate)); Bank59 b(k);
            auto &w=b.wave[index];
            float x=.2f,v=float(w.ratio()*x);
            if(w.x) {simd::set(*w.x,w.lane,x); simd::set(*w.v,w.lane,v);}
            else {k.bx=x; k.bv=v;}
            double e=b.energy(k),last=0;
            for(int n=0;n<rate;++n) {
                CHECK(advance(k,0,2)==0);
                last=b.energy(k)/e;
                peak=std::max(peak,last);
            }
            std::printf("turn 1s peak/E0=%.10g end/E0=%.10g\n",peak,last);
        }
    }
}

int main(int argc, char **argv) {
    CHECK(argc==2);
#ifdef _MSC_VER
    FILE *stream{};
    CHECK(!freopen_s(&stream, argv[1],"wb",stdout));
#else
    CHECK(std::freopen(argv[1],"wb",stdout));
#endif

    std::setvbuf(stdout,nullptr,_IONBF,0);
    counter();
    turns();
    for(int m:{21,45,60,84,96,108}) verify59(m);
    for(int r:{44100,48000,88200,96000}) fixed59(r);
#ifdef SPLIT59
    guards();
#endif
    return 0;
}
