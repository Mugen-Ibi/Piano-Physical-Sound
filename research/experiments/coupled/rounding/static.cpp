#include "physics/strings.cpp"
#include <iostream>
#include <iomanip>
using namespace piano::physics;
using piano::simd::get;
using piano::simd::set;
int main() {
    std::cout << std::setprecision(17);
    std::cout << "rate,key,n,type,stored,analytic,rounded,c,s,r,initial_eq,eq_dx,eq_dv,projected_eq_dx" << std::endl;
    for(int rate:{44100,48000,88200,96000,192000}) {
        auto bank=std::make_unique<Bank>(rate);
        for(auto& k:bank->keys) {
            for(int i=0;i<k.count;++i) {
                auto &t=k.transportTable[i];
                auto &g=k.g[i];
                auto test=[&](const transport::Oscillator& osc,V origC,V origS,V shape,int tag) {
                    V x=splat(1),v=zero();
                    transport::single<false,false>(osc,x,v,splat(1),zero());
                    V ex=osc.equilibrium,ev=zero();
                    transport::single<false,true>(osc,ex,ev,splat(1),splat(1));
                    for(int n=0;n<lanes;++n) {
                        if(tag==4 && n>0)break;
                        if(!get(g.impulse,n)) continue;
                        double c=get(osc.cosine,n),s=get(osc.sine,n),r=get(osc.radius,n),a=get(origC,n),b=get(origS,n);
                        double xp=get(x,n),vp=get(v,n);
                        double eq=get(osc.equilibrium,n);
                        double dx=get(ex,n)-eq;
                        double a1=transport::split?c*c+r*r*s*s:c*c+s*s;
                        std::cout<< rate<<','<<k.midi<<','<<i*lanes+n+1<<','<<tag<<','<<a*a+b*b-1<<','<<a1-1<<','<<xp*xp+vp*vp-1<<','<<c<<','<<s<<','<<r<<','<<eq<<','<<dx<<','<<get(ev,n)<<','<<double(get(shape,n))*dx<<'\n';
                    }
                };
                test(t.side,g.hc,g.hs,g.hProjection,3);
                if(i==0 && k.bShape!=0) test(k.auxiliary,splat(k.bc),splat(k.bs),splat(k.bShape),4);
            }
        }
    }
}
