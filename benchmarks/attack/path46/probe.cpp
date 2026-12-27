#include "four.h"
#include "physics/strings.h"
#include <bit>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <random>

namespace piano::physics {
std::unique_ptr<Strings> makeFour(int);
std::unique_ptr<Strings> makeCounted(int);
extern unsigned reductions;

// Separate destinations model four scalar consumers. Inspect the emitted code.
extern "C" __declspec(noinline) void original(const V* v, float* a, float* b, float* c, float* d) {
    *a = sum(v[0]);
    *b = sum(v[1]);
    *c = sum(v[2]);
    *d = sum(v[3]);
}
extern "C" __declspec(noinline) void candidate(const V* v, float* a, float* b, float* c, float* d) {
    __m128 r = four(v[0], v[1], v[2], v[3]);
    *a = simd::get(r, 0);
    *b = simd::get(r, 1);
    *c = simd::get(r, 2);
    *d = simd::get(r, 3);
}

static unsigned long long checked;
static void equal(const float* a, const float* b, int n) {
    for (int i = 0; i < n; ++i) {
        if (!std::isfinite(a[i]) || std::memcmp(a+i, b+i, sizeof(float))) {
            std::fprintf(stderr, "Mismatch or nonfinite at %llu + %d\n", checked, i);
            std::exit(1);
        }
    }
    checked += n;
}
static void unitTest() {
    // Adjacent-lane summation rounds (2^24 + 1) to 2^24 and returns 1.
    // The required even/odd order returns 2.
    V z = _mm256_setr_ps(16777216.f, 1, -16777216.f, 1, 0, 0, 0, 0);
    if (sum(z) != 2 || simd::get(four(z, z, z, z), 0) != 2) std::exit(3);
    std::mt19937 gen(4601);
    for (int i = 0; i < 65536; ++i) {
        V v[4];
        for (auto& x : v) {
            for (int j = 0; j < 8; ++j) {
                // Include signed zeros and subnormals. Cap exponents to avoid overflow.
                unsigned bits = (gen() & 0x807fffffu) | ((gen() % 251u) << 23);
                if (i < 256)
                    bits = ((i >> j) & 1u) << 31;
                simd::set(x, j, std::bit_cast<float>(bits));
            }
        }
        float a[4], b[4];
        original(v, a, a+1, a+2, a+3);
        candidate(v, b, b+1, b+2, b+3);
        equal(a, b, 4);
    }
    std::printf("unit checked=%llu\n", checked);
}
static void compare(int rate, bool count) {
    auto ref = makeAVX(rate), trial = count ? makeCounted(rate) : makeFour(rate);
    unsigned long long start = checked;
    reductions = 0;
    auto hit = [&](float velocity, float soft) {
        for (int i = 0; i < 88; ++i) {
            int k = (37 * i) % 88;
            float a = ref->strike(k, velocity, soft, 1);
            float b = trial->strike(k, velocity, soft, 1);
            equal(&a, &b, 1);
        }
    };
    auto block = [&](int n, float height) {
        float x[4][64]{}, y[4][64]{}, lift[64];
        std::fill_n(lift, n, height);
        ref->block(x[0], x[1], n, lift, x[2], x[3]);
        trial->block(y[0], y[1], n, lift, y[2], y[3]);
        for (int i = 0; i < 4; ++i) equal(x[i], y[i], n);
        auto& a = ref->bridge;
        auto& b = trial->bridge;
        equal(a.common.data(), b.common.data(), n);
        equal(a.contrast.data(), b.contrast.data(), n);
        equal(a.contact.data(), b.contact.data(), n);
        equal(a.upper.data(), b.upper.data(), n);
        for (int k = 0; k < 88; ++k) equal(a.local[k].data(), b.local[k].data(), n);
    };
    hit(82, 0);
    block(1, 0);
    auto before = reductions;
    block(64, 0);
    unsigned post = reductions - before;
    if (count && (!post || post > 88 * 64)) std::exit(2);
    for (int i = 0; i < 17; ++i) block(64, 0);
    for (int k = 0; k < 88; ++k) ref->dampers[k].held = trial->dampers[k].held = false;
    for (int i = 0; i < 15; ++i) block(64, 0);
    hit(116, 90.f / 127);
    for (int n = 1; n <= 64; ++n) block(n, .4f);
    hit(27, 0);
    for (int i = 0; i < 96; ++i) block(64, 1);
    std::printf("rate=%d checked=%llu", rate, checked - start);
    if (count) std::printf(" counted post1=%u reductions=%u", post, reductions);
    std::puts("");
}
} // namespace piano::physics

int main() {
    piano::physics::unitTest();
    for (int rate : {96000, 88200, 48000, 44100}) {
        piano::physics::compare(rate, false);
        piano::physics::compare(rate, true);
    }
}
