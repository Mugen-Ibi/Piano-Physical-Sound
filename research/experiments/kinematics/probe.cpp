#include <cstdio>
#include <cstdlib>
#include <vector>
#include <fstream>
#include <iomanip>
#include "observed.cpp"

namespace piano::physics {
namespace {
double sqr(double x) { return x*x; }
struct Mode {
    double mass, impulse;
    float *x,*v;
};
struct Data {
    std::vector<Mode> modes;
    std::vector<float> wave;
    double x0{},v0{},d0{},pred{},s0{},sLast{},e0{},prev{},maxstep{},drift{},impact{},loss{},peak{},res{},dx{},cs{},maxd{};
    double impulse{},work{},hammer{},theory{},wire{},start{},vstart{};
    int first{-1},last{-1};
    void init(Key &k) {
        auto addMode=[&](double s,double c,double a,double p,double w,float &x,float &v){
            if(!a||!p)return;
            modes.push_back({std::atan2(s,c)*p/a,a*w,&x,&v});
            cs+=s*a*p*w*w;
        };
        for(int i=0;i<k.count;i++){
            auto &z=k.g[i];
            for(int t=0;t<lanes;t++){
                double a=simd::get(z.impulse,t);
                for(int j=0;j<k.strings;j++)
                    addMode(simd::get(z.s[j],t),simd::get(z.c[j],t),a,simd::get(z.shape,t),k.contactWeight[j],
                            z.x[j].m128_f32[t],z.v[j].m128_f32[t]);
                addMode(simd::get(z.hs,t),simd::get(z.hc,t),a,simd::get(z.hProjection,t),1,
                        z.hx.m128_f32[t],z.hv.m128_f32[t]);
                if(i==0&&t==0)addMode(k.bs,k.bc,a,k.bShape,1,k.bx,k.bv);
            }
        }
        vstart=k.vh;
        start=.5*k.felt.mass*sqr(vstart);
        s0=modal();
        prev=e0=start+s0;
    }
    double modal()const {
        double e=0;
        for(auto &m:modes)e+=m.mass*(sqr(*m.x)+sqr(*m.v));
        return .5*e;
    }
} monitor;
bool enabled{};
void before(Key &k,float force,float freeD) {
    if(!enabled)return;
    monitor.x0=k.xh; monitor.v0=k.vh; monitor.d0=k.compression;
    monitor.pred=freeD-double(force)*k.compliance;
    if(force>0){
        if(monitor.first<0)monitor.first=int(monitor.wave.size());
        monitor.last=int(monitor.wave.size());
        for(auto &m:monitor.modes){
            double dv=m.impulse*force;
            monitor.impact+=m.mass*dv*(*m.v+.5*dv);
        }
    }
    monitor.wave.push_back(force);
}
void after(Key &k,float force) {
    if(!enabled)return;
    double f=force,h=k.dt,m=k.felt.mass,d=k.compression;
    double damp=std::clamp(1.+k.felt.hysteresis*(monitor.pred-monitor.d0)/h,.18,1.9);
    double ref=std::min(950.,k.stiffnessN*std::pow(std::max(0.,500*(monitor.pred+monitor.d0)),double(k.felt.power))*damp);
    monitor.res=std::max(monitor.res,std::abs(f-ref));
    monitor.dx=std::max(monitor.dx,std::abs(d-monitor.pred));
    monitor.maxd=std::max(monitor.maxd,d);
    monitor.peak=std::max(monitor.peak,f);
    monitor.impulse+=f*h;
    monitor.work+=f*(d-monitor.d0);
    monitor.hammer+=.5*m*(sqr(monitor.v0)-sqr(k.vh))-f*(k.xh-monitor.x0);
    monitor.theory+=.5*sqr(f*h)/m;
    monitor.wire+=f*((k.xh-monitor.x0)-(d-monitor.d0));
    double s=monitor.modal(), u=k.stiffnessN*std::pow(std::max(0.,1000*d),double(k.felt.power))*std::max(0.,d)/(1.+k.felt.power);
    double e=.5*m*sqr(k.vh)+s+u;
    if(!(f>=0&&f<=950&&std::isfinite(e)&&std::isfinite(d)&&std::isfinite(monitor.pred)))std::abort();
    monitor.maxstep=std::max(monitor.maxstep,e-monitor.prev);
    monitor.drift=std::max(monitor.drift,e-monitor.e0);
    monitor.prev=e; monitor.sLast=s;
}
std::ofstream rows("records.csv"), wave("force.bin",std::ios::binary);
void one(Bank &b,int rate,int key,int vel,float soft,float bright,bool repeat=false) {
    b.reset();
    auto &k=b.keys[key-21];
    double early=0,late=0;
    auto run=[&](int n){
        float lift[64];std::fill_n(lift,64,1.f);
        for(int i=0;i<n;i+=64){
            float l[64]{},r[64]{},bass[64]{},treble[64]{};
            int frames=std::min(n-i,64);
            b.block(l,r,frames,lift,bass,treble);
            if(enabled)for(int j=0;j<frames;j++)
                (i+j<rate/50?early:late)+=sqr(l[j])+sqr(r[j]);
        }
    };
    if(repeat)for(int j=0;j<3;j++){b.strike(key-21,vel,soft,bright);run(3087);}
    b.strike(key-21,vel,soft,bright);
    monitor={};monitor.init(k);enabled=true;
    run(rate/5);
    enabled=false;
    double h=k.dt,m=k.felt.mass,E=monitor.e0;
    auto &w=monitor.wave;
    wave.write(reinterpret_cast<const char*>(w.data()),w.size()*sizeof(float));
    rows<<rate<<','<<key<<','<<vel<<','<<soft<<','<<bright<<','<<repeat<<','<<w.size()<<','<<monitor.first<<','<<monitor.last;
    for(double x:{monitor.vstart,m,double(k.stiffnessN),double(k.felt.power),double(k.felt.hysteresis),
                monitor.cs,(k.compliance-monitor.cs)*m/(h*h),monitor.start,E,monitor.peak,monitor.impulse,-k.vh/monitor.vstart,monitor.maxd,double(k.compression),
                monitor.res,monitor.dx,std::abs(m*(monitor.vstart-k.vh)-monitor.impulse)/(m*monitor.vstart),monitor.prev/E,monitor.maxstep/E,monitor.drift/E,
                monitor.work/E,monitor.hammer/E,monitor.theory/E,monitor.wire/E,monitor.impact/E,(monitor.impact-(monitor.sLast-monitor.s0))/E,
                early,late,double(w.at(1))})rows<<','<<x;
    rows<<'\n';
}
}
}
int main(){
    using namespace piano::physics;
    rows<<std::setprecision(17)<<"rate,key,vel,soft,bright,repeat,n,first,last,v,m,K,p,eta,Cs,gamma,Ein,E0,peak,J,bounce,dmax,endD,res,dx,momentum,ratio,step,drift,work,hammer,half,wire,impact,loss,early,late,sample1\n";
    for(int rate:{44100,48000,96000,192000}){
        auto bank=std::make_unique<Bank>(rate);
        for(int key=21;key<=108;key++)
            for(float soft:{0.f,1.f})
                for(float bright:{.5f,1.f,1.5f})
                    for(int vel:{1,8,32,76,102,127})one(*bank,rate,key,vel,soft,bright);
        if(rate==44100)one(*bank,rate,51,127,0,1.5f,true);
    }
    return rows&&wave?0:1;
}
