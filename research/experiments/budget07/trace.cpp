#include <vector>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <algorithm>

struct Entry {
    int life, remaining;
    float predicted, force;
};
std::array<std::vector<Entry>,88> logbook;
int batched = 0;
void record(int midi, int life, int contact, float predicted, float force) {
    if (!std::isfinite(predicted) || !std::isfinite(force)) std::abort();
    logbook[midi-21].push_back({life,contact,predicted,force});
}

#include BANK

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    using namespace piano::physics;
    FILE *out{};
    if (fopen_s(&out, argv[1], "wb")) return 3;
    unsigned long long total=0;
    for (int rate : {44100,48000,88200,96000}) {
        auto bank=makeAVX(rate);
        _mm_setcsr(_mm_getcsr() | 0x8040u);
        for (int round=0; round<30; ++round) {
            if (round%10==0) bank->reset();
            for (int key=0; key<88; ++key) {
                if (round%10==4 && key%3) bank->stopCourse(key);
                else if (round%10==5 && key%2) bank->dampers[key].held=false;
                else bank->strike(key,float((key*19+round*29)%127+1), round%10==7 ? .93f : 0.f, .89f);
            }
            int left=round%10==9 ? 5000 : 257;
            for (int i=0; left>0; ++i) {
                constexpr int lengths[]{1,7,8,31,47,61,64,64};
                const int n=std::min(lengths[i%8],left);
                std::array<float,64> a{},b{},c{},d{},lift{};
                lift.fill(round%10==5 ? .3f : 0.f);
                bank->block(a.data(),b.data(),n,lift.data(),c.data(),d.data());
                left-=n;
            }
        }
        for (auto &key:logbook) {
            size_t count=key.size();
            if (std::fwrite(&count,sizeof(count),1,out)!=1 ||
                std::fwrite(key.data(),sizeof(Entry),count,out)!=count) return 4;
            total+=count;
            key.clear();
        }
    }
    std::printf("events=%llu batched=%d\n",total,batched);
    return std::fclose(out);
}
