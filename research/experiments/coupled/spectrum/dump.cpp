#include <fstream>
#include <iomanip>
#include <limits>
#include "physics/strings.cpp"

namespace piano::physics {
// Deterministic, exactly representable displacements. Exercise the real
// strike projection as a separate check on the reconstructed dot product.
float seedX(int n, int j) { return float((17*n+13*j)%31-15)/16.f; }
int extract() {
    std::ofstream modes("modes.csv"), keys("keys.csv");
    modes << std::setprecision(17)
          << "rate,key,n,S,pad,a,P,L,H,c0,s0,c1,s1,c2,s2,hc,hs,r0,rh\n";
    keys << std::setprecision(17)
         << "rate,key,S,soft,w0,w1,w2,norm,y,bc,bs,bP,bPickup,rb,mh,h\n";
    for (int rate : {44100,48000,88200,96000,192000}) {
        auto bank=std::make_unique<Bank>(rate);
        for (auto &k:bank->keys) {
            const auto scale=scaleAt(k.midi);
            const Regulation reg(k.midi);
            double rb=0;
            for (int i=0;i<k.count;++i) for (int t=0;t<lanes;++t) {
                auto &z=k.g[i];
                auto get=[&](V v){return simd::get(v,t);};
                const int n=i*lanes+t+1;
                const float f=partial(scale.f,scale.b,n);
                const bool pad=f>std::min(.38f*rate,16000.f);
                double rn=0,rh=0;
                if (!pad) {
                    const auto loss=lossRates(reg,scale,partition(reg,n,f),n,f);
                    rn=std::exp(-double(k.dt)*loss.wire);
                    rh=std::exp(-double(k.dt)*loss.lateral);
                    if (n==1) rb=rh*std::exp(double(k.dt)*.95f*reg.upperTreble);
                }
                modes<<rate<<','<<k.midi<<','<<n<<','<<k.strings<<','<<pad
                     <<','<<get(z.impulse)<<','<<get(z.shape)<<','<<get(z.commonLoss)
                     <<','<<get(z.hProjection);
                for(int j=0;j<3;++j)
                    modes<<','<<get(z.c[j])<<','<<get(z.s[j]);
                modes<<','<<get(z.hc)<<','<<get(z.hs)<<','<<rn<<','<<rh<<'\n';
            }
            for(float soft:{0.f,.15f,.5f,.75f,1.f}) {
                k.reset();
                for(int i=0;i<k.count;++i) for(int t=0;t<lanes;++t) {
                    auto &z=k.g[i];
                    const int n=i*lanes+t+1;
                    for(int j=0;j<k.strings;++j) simd::set(z.x[j],t,seedX(n,j));
                    simd::set(z.hx,t,seedX(n,3));
                }
                k.bx=seedX(1,4);
                k.strike(76.f,soft,1.f);
                keys<<rate<<','<<k.midi<<','<<k.strings<<','<<soft;
                for(int j=0;j<3;++j) keys<<','<<k.contactWeight[j];
                keys<<','<<k.projectionNorm<<','<<k.xh<<','<<k.bc<<','<<k.bs
                    <<','<<k.bShape<<','<<k.bPickup<<','<<rb<<','<<k.felt.mass<<','<<k.dt<<'\n';
            }
        }
    }
    modes.close(); keys.close();
    return modes && keys ? 0 : 1;
}
}
int main(){return piano::physics::extract();}
