#include "physics/strings.cpp"
#include <cstdio>
#include <limits>
#include <cstdlib>
#ifdef CONTROL59
namespace piano::physics {
#include "felt59.h"
}
#endif
using namespace piano::physics;
using namespace piano;
static void check(bool ok, int line) {
    if (!ok) { std::fprintf(stderr,"failed line %d\n",line); std::abort(); }
}
#define REQUIRE(x) check((x),__LINE__)
static double sq(double x) { return x*x; }

static float advance(Key &k, float damper, bool uniform=false) {
    float f=0, t=0, out=0;
    k.contactGain=1; // observe force directly, no feedback
    auto run = [&]<int S>() {
        return uniform ? k.step<S,true,Key::Loss::blowOnly,true>(damper,f,t)
                       : k.step<S,true>(damper,f,t);
    };
    out = k.strings==1 ? run.template operator()<1>() :
          k.strings==2 ? run.template operator()<2>() : run.template operator()<3>();
    REQUIRE(f>=0 && f<=950 && std::isfinite(k.vh+k.xh+k.compression+out+t+k.across));
    return f;
}
static double gap(const Key &k) {
    double q=double(k.bx)*k.bShape;
    for(int i=0;i<k.count;++i) {
        const Group &z=k.g[i];
        for(int m=0;m<lanes;++m) {
            double x=0;
            for(int j=0;j<k.strings;++j) x+=double(simd::get(z.x[j],m))*k.contactWeight[j];
            q+=x*simd::get(z.shape,m)+double(simd::get(z.hx,m))*simd::get(z.hProjection,m);
        }
    }
    return k.xh-q;
}

static void bank() {
    double mismatch=0, maxForce=0, minCompliance=1, minD=0, residual=0;
    int starts=0, delayed=0, silent=0, timedOut=0, endHits=0;
    for(float rate:{44100.f,48000.f,88200.f,96000.f}) for(int midi=21;midi<=108;++midi) {
        Key k{}; Damper d{}; k.damperState=&d; k.init(midi,rate);
        k.strike(64,0,1); k.pendingAxial=k.vh=0;
        for(int i=0;i<32;++i) REQUIRE(advance(k,0)==0 && gap(k)==0 && k.reach<3>()<=1.001e-7);
        k.reset();
        for(int pass=0;pass<3;++pass) {
            k.strike(pass==0?127:pass==1?12:84,pass==1?1.f:0.f,1);
            const bool uniform=pass!=1;
            const Felt59 law({0,0,0,k.dt,k.stiffnessN,k.felt.power,k.felt.hysteresis});
            bool prev=false, ever=false;
            int count=0;
            while(k.contact>0) {
                float before=k.compression;
                k.pedalLoss=uniform?0:.001f;
                k.slideLoss=uniform?0:.0007f;
                const double f=advance(k,k.pedalLoss+k.extraLoss,uniform);
                k.extraLoss*=k.lossRetention;
                minCompliance=std::min(minCompliance,double(k.compliance));
                maxForce=std::max(f,maxForce);
                mismatch=std::max(mismatch,std::abs(gap(k)-k.compression));
                if(f>0) {
                    if(!prev) { ++starts; if(!ever && count>0) ++delayed; }
                    ever=true;
                    if(before>0 && k.compression<=0) ++endHits;
                }
                const double delta=double(k.compression)-before;
                minD=std::min(minD,(f-law.secant(before,k.compression))*delta);
#ifdef DG59
                residual=std::max(residual,std::abs(f-law.load<true>(before,k.compression,k.dt)));
#endif
                prev=f>0; ++count;
                REQUIRE(count<=int(.051*rate));
            }
            silent+=!ever;
            timedOut+=prev;
        }
    }
    REQUIRE(minCompliance>0);
    std::printf("bank starts=%d delayed=%d silent=%d activeAtEnd=%d releaseSteps=%d maxF=%.9g minC=%.9g gap_m=%.9g minD_J=%.9g\n",
        starts,delayed,silent,timedOut,endHits,maxForce,minCompliance,mismatch,minD);
#ifdef DG59
    std::printf("max_actual_force_residual_N=%.9g\n",residual);
#endif
}

static void single(double freq, double eta, int rate, bool rigid=false) {
    Key k{}; k.count=1; k.strings=1; k.dt=1.f/rate; k.contact=rate/40;
    k.contactWeight[0]=1; k.projectionNorm=1;
    k.vh=3; k.felt.mass=.004f; k.stiffnessN=500; k.felt.power=2.35f; k.felt.hysteresis=float(eta);
    const double dt=k.dt, mass=k.felt.mass, v0=k.vh, e0=.5*mass*v0*v0;
    const double omega=6.283185307179586*freq, w=omega*dt, M=.002;
    Group &z=k.g[0];
    const float shape=rigid?0:float(1/omega), impulse=rigid?0:float(dt/M);
    simd::set(z.shape,0,shape); simd::set(z.impulse,0,impulse);
    simd::set(z.s[0],0,float(std::sin(w))); simd::set(z.c[0],0,float(std::cos(w)));
#ifdef CONTROL59
    k.compliance=float(dt*dt/mass + shape*impulse*std::sin(w));
#else
    const auto b=hold59(w,0,impulse);
    simd::set(z.fx[0],0,float(b.x)); simd::set(z.fv[0],0,float(b.v));
#endif
    const Felt59 law({0,0,0,k.dt,k.stiffnessN,k.felt.power,k.felt.hysteresis});
    double J=0, D=0, actual=0, minActual=0, minD=0, wmode=0, maxStep=0, work=0, forcePeak=0;
    auto energy=[&](){return .5*M*(sq(simd::get(z.x[0],0))+sq(simd::get(z.v[0],0)));};
    while(k.contact) {
        const double x=k.compression, q=shape*simd::get(z.x[0],0), e=energy(), h=k.xh;
        const double f=advance(k,0,true), y=k.compression;
        J+=f*dt; forcePeak=std::max(forcePeak,f);
        const double dw=f*(double(shape)*simd::get(z.x[0],0)-q);
        wmode+=dw;
        maxStep=std::max(maxStep,std::abs(energy()-e-dw));
        work+=f*(k.xh-h);
        const double de=(law.load<true>(x,y,dt)-law.secant(x,y))*(y-x);
        D+=de; minD=std::min(minD,de);
        const double actualD=(f-law.secant(x,y))*(y-x);
        actual+=actualD; minActual=std::min(minActual,actualD);
    }
    const double kinetic=.5*mass*sq(k.vh);
    const double err=(kinetic+energy()+law.potential(k.compression)+D-e0)/e0;
    const double mom=(mass*(k.vh-v0)+J)/(mass*v0);
    std::printf("%s %d %.0f eta=%.2g J=%.9g peak=%.8g dP=%.4g dE=%.5g mode=%.4g hammer=%.4g maxStep=%.4g minD=%.4g realized=%.5g minReal=%.4g\n",
        rigid?"wall":"mode",rate,freq,eta,J,forcePeak,mom,err,(energy()-wmode)/e0,
        (kinetic+work-e0)/e0,maxStep/e0,minD,err+(actual-D)/e0,minActual);
    REQUIRE(k.vh<0 && k.compression<0 && minD>=0);
#ifdef DG59
    REQUIRE(std::abs(err)<1e-5 && std::abs(mom)<1e-5);
#endif
}

static void integrals() {
    double maxB=0,maxErr=0;
    for(double w:{.001, .6, 2.38}) for(double a:{0.,.0001,.12}) {
        // Simpson quadrature of the forced solution and independent work terms.
        const int n=4096;
        double sx=0,sv=0,loss=0,drift=0;
        const double x0=.7,v0=-.2,f=1.8;
        for(int i=0;i<=n;++i) {
            const double s=double(i)/n, weight=(i==0||i==n?1:i%2?4:2)/(3.*n);
            const double c=std::exp(-a*s)*std::cos(w*s), t=std::exp(-a*s)*std::sin(w*s);
            sx+=weight*t; sv+=weight*c;
            const auto u=hold59(w*s,a*s,f*s);
            const double x=c*x0+t*v0+u.x, v=c*v0-t*x0+u.v;
            loss+=weight*a*(x*x+v*v);
            drift+=weight*a*f*x/w;
            if(i==n) {
                const double err=.5*(x*x+v*v-x0*x0-v0*v0)+loss-f*(x-x0)/w-drift;
                maxErr=std::max(maxErr,std::abs(err));
            }
        }
        const auto b=hold59(w,a,1);
        maxB=std::max(maxB,std::max(std::abs(b.x-sx),std::abs(b.v-sv)));
    }
    const Felt59 law({0,0,0,.00002f,500,2.35f,.1f});
    for(double x:{-.002,0.,.0001,.001,.003}) for(double y:{-.001,0.,.0002,.001,.004}) {
        REQUIRE(std::abs(law.secant(x,y)*(y-x) - (law.potential(y)-law.potential(x)))<1e-12);
        REQUIRE((law.load<true>(x,y,.00002)-law.secant(x,y))*(y-x)>=0);
    }
    std::printf("hold_max=%.4g damped_work_abs=%.4g\n",maxB,maxErr);
    REQUIRE(maxB<1e-12 && maxErr<1e-10);
}

#ifdef DG59
#include "ledger.h"
#endif
int main(int argc, char **argv) {
    REQUIRE(argc==2);
#ifdef _MSC_VER
    FILE *stream{};
    REQUIRE(!freopen_s(&stream, argv[1],"wb",stdout));
#else
    REQUIRE(std::freopen(argv[1],"wb",stdout));
#endif
    const float bad=std::numeric_limits<float>::quiet_NaN();
    for(const auto &args : {Contact{bad,0,1,1,1,1,0},Contact{1,0,-1,1,1,1,0},
                            Contact{1,0,1,0,1,1,0},Contact{1,0,1,1,0,1,0},
                            Contact{1,0,1,1,1,1,-1}})
        REQUIRE(std::isnan(solve59<true>(args)));
#ifdef DG59
    for(int m:{21,45,60,84,96,108}) for(float s:{0.f,1.f}) ledger(m,s);
#endif
    integrals();
    for(double f:{100.,16000.}) for(double eta:{0.,.12}) single(f,eta,44100);
    for(int r:{48000,96000,192000,384000}) single(100,0,r,true);
    bank();
}
