#include <bit>
#include <cstdio>
struct Work {
    int single{}, scalarSteps{}, packed{}, rounds{}, idle{}, follow{}, mix{};
} work;
#include BANK

int main() {
    _mm_setcsr(_mm_getcsr() | 0x8040u);
    std::puts("kind,parity,phase,scalar,scalar_steps,packed,rounds,idle,follow,mix");
    for (int kind : {1,2,5,6,7,8}) {
        auto bank = piano::physics::makeAVX(96000);
        Work count[2][8]{};
        for (int i = -100; i < 1024; ++i) {
            const int parity = i < 0 ? 0 : (i/64)%2;
            work = i>=0 && i%64<8 ? count[parity][i%64] : Work{};
            if (i == -100 || i%32 == 0) {
                bool strike = i == -100 || i%64 == 0;
                bool variable = kind == 2 || kind == 5 || kind == 6;
                float soft = kind == 1 || kind == 5 ? 0.f :
                             kind == 6 || kind == 7 || (i/64)%2 ? 1.f : 0.f;
                for (int j=0; j<88; ++j) {
                    float v = variable ? float(20+(17*j+43*((i+128)/64))%108) : 70.f;
                    if (strike) bank->strike(j,v,soft,1);
                    else bank->dampers[j].held=false;
                }
            }
            float a[320]{};
            bank->block(a,a+64,64,a+128,a+192,a+256);
            if (i>=0 && i%64<8) count[parity][i%64] = work;
        }
        for (int p : {0,1}) for (int phase=0; phase<8; ++phase) {
            auto &c = count[p][phase];
            std::printf("%d,%d,%d,%d,%d,%d,%d,%d,%d,%d\n",kind,p,phase,c.single,c.scalarSteps,c.packed,
                        c.rounds,c.idle,c.follow,c.mix);
        }
    }
}
