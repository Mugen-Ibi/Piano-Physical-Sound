#include "count.h"
#include "trace.h"
#include "physics/strings.h"
#include <immintrin.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>

namespace piano::physics {
#ifdef ADDRESS_TEST
std::unique_ptr<Strings> makeCursor(int);
std::unique_ptr<Strings> makeLean(int);
#elif defined(SPLIT_TEST)
std::unique_ptr<Strings> makePlain(int);
std::unique_ptr<Strings> makeSplit(int);
#elif defined(TRACE_TEST)
std::unique_ptr<Strings> makeWitness(int);
std::unique_ptr<Strings> makeVerify(int);
Trace trace46[2]{};
static std::uint64_t contacts{}, tracked{}, groups{}, unloaded{}, fallback{};
static void compareTrace() {
    auto& x = trace46[0];
    auto& y = trace46[1];
    if (x.used != y.used || std::memcmp(x.row, y.row, x.used * sizeof(Sample))) std::exit(4);
    contacts += x.used;
    for (int i = 0; i < x.used; ++i) {
        const auto& z = x.row[i];
        if (!std::isfinite(z.push) || !std::isfinite(z.compression) ||
            !std::isfinite(z.position) || !std::isfinite(z.velocity)) std::exit(5);
        if (z.tracked && !z.shifted) {
            ++tracked;
            groups += z.groups;
            unloaded += z.push == 0;
        }
        fallback += z.shifted && z.tracked;
    }
    x.used = y.used = 0;
}
#else
std::unique_ptr<Strings> makeBoth(int);
std::unique_ptr<Strings> makeMeter(int);
#endif
Totals bins[2][2][3]{};
int epoch = 0, window = -1;
using U = std::uint64_t;
static U checked;

static void same(const float* a, const float* b, const float* c, int n) {
    if (std::memcmp(a, b, n * sizeof(float)) || std::memcmp(a, c, n * sizeof(float))) {
        std::fprintf(stderr, "bit mismatch at range %llu, length %d\n", checked, n);
        std::exit(1);
    }
    for (int i = 0; i < n; ++i)
        if (!std::isfinite(a[i])) std::exit(2);
    checked += n;
}

struct Test {
    std::unique_ptr<Strings> a, b, c;
#ifdef ADDRESS_TEST
    explicit Test(int rate) : a(makeAVX(rate)), b(makeCursor(rate)), c(makeLean(rate)) {}
#elif defined(SPLIT_TEST)
    explicit Test(int rate) : a(makeAVX(rate)), b(makePlain(rate)), c(makeSplit(rate)) {}
#elif defined(TRACE_TEST)
    explicit Test(int rate) : a(makeAVX(rate)), b(makeWitness(rate)), c(makeVerify(rate)) {}
#else
    explicit Test(int rate) : a(makeAVX(rate)), b(makeBoth(rate)), c(makeMeter(rate)) {}
#endif
    void hit(float velocity, float soft, float brightness) {
        for (int i = 0; i < 88; ++i) {
            const int k = (37 * i) % 88;
            float x = a->strike(k, velocity, soft, brightness);
            float y = b->strike(k, velocity, soft, brightness);
            float z = c->strike(k, velocity, soft, brightness);
            same(&x, &y, &z, 1);
        }
    }
    void off() {
        for (int k = 0; k < 88; ++k)
            a->dampers[k].held = b->dampers[k].held = c->dampers[k].held = false;
    }
    void block(int n, float height = 0.f) {
        float x[4][64]{}, y[4][64]{}, z[4][64]{}, lift[64];
        std::fill_n(lift, n, height);
        a->block(x[0], x[1], n, lift, x[2], x[3]);
        b->block(y[0], y[1], n, lift, y[2], y[3]);
        c->block(z[0], z[1], n, lift, z[2], z[3]);
#ifdef TRACE_TEST
        compareTrace();
#endif
        for (int i = 0; i < 4; ++i) same(x[i], y[i], z[i], n);
        for (auto p : {&BridgeField::common, &BridgeField::contrast, &BridgeField::contact, &BridgeField::upper})
            same((a->bridge.*p).data(), (b->bridge.*p).data(), (c->bridge.*p).data(), n);
        for (int i = 0; i < 88; ++i)
            same(a->bridge.local[i].data(), b->bridge.local[i].data(), c->bridge.local[i].data(), n);
    }
};

static void repeat() {
    Test trial(96000);
    for (int i = 0; i < 120; ++i) {
        epoch = !!i;
        // 48000 = 750 callbacks. Strike at 127, release at 36127 = 564*64+31.
        for (int j = 0; j < 750; ++j) {
            window = j == 2 || j == 3 ? j - 2 : -1;
            if (j == 1) {
                trial.block(63);
                trial.hit(82, 0, 1);
                trial.block(1);
            } else if (j == 564) {
                trial.block(31);
                trial.off();
                trial.block(33);
            } else {
                trial.block(64);
            }
        }
    }
    if (checked != 96000ull * 60 * 96 + 120 * 88) std::exit(3);
    std::printf("repeat checked=%llu\n", checked);
#if !defined(ADDRESS_TEST) && !defined(SPLIT_TEST)
    std::puts("epoch,post,wires,samples,modes,impacts,predicted,positive,iterations,tracked,weighted,general,open,blow,oneGroup,capture,recheck,ongoing,blowPredicted,blowCapture");
    for (int e = 0; e < 2; ++e)
        for (int d = 0; d < 2; ++d)
            for (int s = 0; s < 3; ++s) {
                const auto& x = bins[e][d][s];
                std::printf("%d,%d,%d", e, d+1, s+1);
                for (auto v : {x.samples, x.modes, x.impacts, x.predicted, x.positive, x.iterations,
                               x.tracked, x.weighted, x.general, x.open, x.blow, x.oneGroup, x.capture,
                               x.recheck, x.ongoing, x.blowPredicted, x.blowCapture})
                    std::printf(",%llu", v);
                std::puts("");
            }
#endif
}

static void edges(int rate) {
    const auto before = checked;
    Test trial(rate);
    trial.hit(82, 0, 1);
    for (int i = 1; i <= 64; ++i) trial.block(i);
    trial.off();
    for (int i = 0; i < 16; ++i) trial.block(64);
    trial.hit(116, 90.f / 127, .7f);
    for (int i = 64; i > 0; --i) trial.block(i, .35f);
    trial.hit(27, 0, 1.3f);
    for (int i = 0; i < 9; ++i) trial.block(64, 1);
    trial.off();
    for (int i = 0; i < 96; ++i) trial.block(64, i < 24 ? .45f : 0);
    std::printf("edges rate=%d checked=%llu\n", rate, checked - before);
}
} // namespace piano::physics

int main() {
    unsigned csr = _mm_getcsr();
    _mm_setcsr(csr | 0x8040u);
#ifndef TRACE_TEST
    piano::physics::repeat();
#endif
    for (int rate : {96000, 88200, 48000, 44100}) piano::physics::edges(rate);
#ifdef TRACE_TEST
    using namespace piano::physics;
    if (!(tracked && unloaded && fallback)) std::exit(6);
    std::printf("contacts=%llu tracked=%llu groups=%llu unloaded=%llu fallback=%llu\n",
                contacts, tracked, groups, unloaded, fallback);
#endif
    _mm_setcsr(csr);
}
