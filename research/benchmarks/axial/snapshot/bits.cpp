#include "physics/strings.cpp"
#include <cstdint>
#include <cstdio>
#include <cstring>
using namespace piano::physics;
template<int K> __declspec(noinline) V actual(float *p) {
#ifdef AXIAL_PATCHED
    auto u = _mm256_load_ps(p);
    return Axial::shifted<K>(u, _mm256_permute2f128_ps(u, _mm256_load_ps(p+8), 0x21));
#else
    return _mm256_loadu_ps(p + K);
#endif
}
int main() {
    Axial z{};
    unsigned n{};
    for (unsigned pass = 0; pass < 2; ++pass) {
        unsigned i{};
        for (auto a : {z.x,z.v}) {
            for (int j = 0; j < 48; ++j, ++i) {
                uint32_t u = (i+1)*0x9e3779b9u;
                if (pass) {
                    uint32_t special[]{0,0x80000000,1,0x80000001,0x7f800000,0xff800000,0x7fc12000+i,0xff801000+i};
                    u = special[j%8];
                }
                std::memcpy(a+j,&u,4);
            }
            for (int g=1; g<=5; ++g)
                for (int j=0; j<g; ++j) {
                    auto p = a+8*j;
                    V result[]{actual<1>(p),actual<2>(p),actual<3>(p)};
                    for (int k=1; k<=3; ++k) {
                        if (std::memcmp(&result[k-1],p+k,32)) return 1;
                        n+=8;
                    }
                }
        }
    }
    std::printf("%u\n",n);
}
