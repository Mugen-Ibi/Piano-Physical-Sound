// Isolate an upper-register frame response without strings, room, I/O or injected noise.
#include "physics/returns.h"
#include <cmath>
#include <cstdio>

using namespace piano;

int main() {
    constexpr float hz[] = {84,109,137,155,171,196,206,225,246,267,296,
                            315,343,368,397,437,484,521,576,615,658,734,
                            841,957,1327,1489,1578,1678,1778,2111,2457,3041};
    for(int rate : {44100,48000,88200,96000}) {
        const float dt=1.f/rate;
        for(int i=0;i<32;i+=4) {
            physics::Frame p{};
            double total[4]{},attack[4]{},body[4]{};
            for(int j=0;j<4;++j) {
                p.tune(j,hz[i+j],dt);
                simd::set(p.x,j,1.f);
            }
            for(int n=0;n<rate*3;++n) {
                const auto sample=p.next();
                for(int j=0;j<4;++j) {
                    const double out=simd::get(sample,j);
                    if(!std::isfinite(out))return 1;
                    total[j]+=out*out;
                    if(n<rate/50)attack[j]+=out*out;
                    else if(n<rate/5)body[j]+=out*out;
                }
            }
            for(int j=0;j<4;++j)
                std::printf("%d %.0f %.17g %.17g %.17g %.17g %.17g %.17g %.17g\n",rate,hz[i+j],
                    double(simd::get(p.c,j)),double(simd::get(p.s,j)),double(simd::get(p.level,j)),
                    double(simd::get(p.side,j)),total[j],attack[j],body[j]);
        }
    }
}
