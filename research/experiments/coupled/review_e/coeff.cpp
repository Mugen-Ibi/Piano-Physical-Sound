#include "physics/strings.cpp"
#include <iomanip>
#include <iostream>
#include <memory>
using namespace piano::physics;
using piano::simd::get;

int main() {
    std::cout << std::setprecision(17);
    for (int hz : {44100,48000,88200,96000,192000}) {
        auto bank = std::make_unique<Bank>(hz);
        for (int key=21;key<=108;key++) {
            const auto& k = bank->keys[key-21];
            for (int i=0;i<k.count*lanes;i++) {
                const auto& g=k.g[i/lanes];
                const int n=i%lanes;
                if (!get(g.impulse,n)) continue;
                std::cout << hz << ' ' << key << ' ' << i << ' ' << k.strings << ' '
                          << get(g.commonLoss,n) << ' ' << get(g.impulse,n) << ' ' << get(g.shape,n);
                for(int j=0;j<k.strings;j++)
                    std::cout << ' ' << get(g.c[j],n) << ' ' << get(g.s[j],n);
                std::cout << ' ' << get(g.hc,n) << ' ' << get(g.hs,n);
                if(!i && k.bShape) std::cout << ' ' << k.bc << ' ' << k.bs;
                std::cout << '\n';
            }
        }
    }
}
