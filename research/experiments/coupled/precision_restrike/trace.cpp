// Adapted from R38d measurements.zip trace.cpp. One sample at a time.
#include "physics/strings.cpp"
#include <iostream>
#include <iomanip>
#include <stdexcept>
namespace piano::physics {
namespace {
void read(Bank &b,int n){
    float l[64]{},r[64]{},bass[64]{},hi[64]{},lift[64];
    std::fill_n(lift,n,1.f);
    b.block(l,r,n,lift,bass,hi);
}
double wire(const Key &k) {
#ifndef LEGACY
    // The single-precision taps are not the mechanical state of D/F.
    double y=0;
    for(int i=0;i<k.count*lanes;++i) {
        const auto &z=k.mechanical[i];
        for(int j=0;j<k.strings;++j)
            y+=z.normal[j].x*z.normal[j].p*k.contactWeight[j];
        y+=z.side.x*z.side.p;
    }
    return y+k.auxiliary.x*k.auxiliary.p;
#else
    using simd::get;
    double y=0;
    for(int i=0;i<k.count;i++) {
        const auto &z=k.g[i];
        for(int n=0;n<lanes;n++) {
            for(int j=0;j<k.strings;j++)
                y+=double(get(z.x[j],n))*get(z.shape,n)*k.contactWeight[j];
            y+=double(get(z.hx,n))*get(z.hProjection,n);
        }
    }
    return y+double(k.bx)*k.bShape;
#endif
}
// Old predictor, evaluated on the current state. Both tests are unshifted.
Contact legacy(const Key &k){
    ContactSum p;
    for(int i=0;i<k.count;i++){
        const auto &z=k.g[i];
        V x=zero();
        for(int j=0;j<k.strings;j++){
            if(k.contactWeight[j]!=1)throw std::logic_error("unexpected weight");
            x=add(x,add(mul(z.c[j],z.x[j]),mul(z.s[j],z.v[j])));
        }
        V h=add(mul(z.hc,z.hx),mul(z.hs,z.hv));
        p.accumulate(i,mul(x,z.shape),mul(h,z.hProjection));
    }
    float f=k.xh+k.dt*k.vh-sum(p)-(k.bc*k.bx+k.bs*k.bv)*k.bShape;
    return {f,k.compression,k.compliance,k.dt,k.stiffnessN,k.felt.power,k.felt.hysteresis};
}
void run(int rate,int midi,int count,int spacing,int length){
    auto bank=std::make_unique<Bank>(rate);
    auto &b=*bank;
    auto &k=b.keys[midi-21];
    for(int j=0;j<count;j++){
        b.strike(midi-21,127,0,1.5f);
        for(int i=0;i<spacing;i+=64)read(b,std::min(64,spacing-i));
    }
    b.strike(midi-21,127,0,1.5f);
    for(int i=0;i<length;i++){
        const bool active=k.contact>0;
        const auto old=legacy(k);
        double x0=k.compression,mem=0,free=old.freeCompression,c=old.compliance;
        double xh=k.xh,vh=k.vh;
#ifndef LEGACY
        mem=k.material.memory;x0=k.gap38;xh=k.strikeX;vh=k.strikeV;
#endif
        const double y0=wire(k);
        read(b,1);
        double solver=0,stored=k.compression,x1=k.xh,res=0;
        int iterations=0;
        if(active){
#ifdef LEGACY
            ContactTrace stats;
            solver=solveContact(old,stats);
            iterations=stats.iterations;
#else
            solver=k.reaction38.force;res=k.reaction38.residual;iterations=k.reaction38.iterations;
            stored=k.gap38;free=k.free38;c=k.compliance38;x1=k.strikeX;
#endif
        }
        if(float(solver)*k.contactGain!=b.bridge.contact[0])throw std::logic_error("force mismatch");
        double applied=double(float(solver));
#ifndef LEGACY
        if(transport::mode==transport::Memory::full)applied=solver;
#endif
        const double projection=midi==51?.48:1.-.52*ease(5.f/13.f);
        std::cout<<midi<<','<<i<<','<<active<<','<<iterations;
        for(double z:{double(k.dt),double(k.felt.mass),double(k.stiffnessN),double(k.felt.power),double(k.felt.hysteresis),
                     xh,vh,y0,x0,mem,free,c,solver,res,applied,b.bridge.contact[0]/projection,
                     x1,wire(k),stored,double(old.freeCompression),double(old.compliance),double(old.compression)})
            std::cout<<','<<z;
        std::cout<<'\n';
    }
}
}
}
int main(){
    std::cout<<std::setprecision(17)<<"midi,i,active,it,dt,mass,K,power,hysteresis,xh,vh,y0,x0,mem,free,C,solver,res,applied,bridge,x1,y1,stored,oldFree,oldC,oldX0\n";
    piano::physics::run(44100,51,3,3087,2);
    piano::physics::run(96000,37,128,32,128);
}
