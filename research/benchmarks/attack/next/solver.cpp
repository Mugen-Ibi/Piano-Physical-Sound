// R41 pilot guard, independent of the instrument's velocity and key tables.
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include "baseline.h"
#include "numerics/contact.h"

namespace {
std::uint64_t samples{}, stalls{}, empty{}, saturated{}, cap{}, seven{};
bool compare(piano::physics::Contact x) {
    piano::reference::ContactTrace a{};
    piano::physics::ContactTrace b{};
    const piano::reference::Contact ref{x.freeCompression, x.compression, x.compliance, x.dt,
                                        x.stiffnessN, x.power, x.hysteresis};
    const float old = piano::reference::solveContact(ref, a);
    const float value = piano::physics::solveContact(x, b);
    auto bits = [](float v) { return std::bit_cast<std::uint32_t>(v); };
    if (!std::isfinite(value) || !(0 <= value && value <= 950) || a.stalls != b.stalls ||
        a.iterations != b.iterations || bits(old) != bits(value) ||
        bits(piano::reference::solveContact(ref)) != bits(old) ||
        bits(piano::physics::solveContact(x)) != bits(value)) {
        std::fprintf(stderr, "Different contact at %llu (%.9g,%.9g)\n",
                     static_cast<unsigned long long>(samples), old, value);
        return false;
    }
    ++samples;
    empty += b.iterations == 0;
    stalls += b.stalls;
    cap += b.iterations == 1;
    seven += b.iterations == 7;
    saturated += value == 950;
    return true;
}
}

int main() {
    // Fixed order and conversion from integer to binary32, with no hidden
    // distribution implementation. The log sweep is diagnostic, not a prior.
    std::mt19937 rng(4111);
    auto unit = [&] { return float(rng() >> 8) * 0x1p-24f; };
    for (int hz : {44100, 48000, 88200, 96000}) {
        const float dt = 1.f / hz;
        for (int i = 0; i < 250000; ++i) {
            float initial = .004f * (2*unit()-1);
            const float offset = (2*unit()-1) * dt * 24;
            float free = initial + offset;
            const float compliance = std::exp2(-26.f + 12*unit());
            const float stiffness = std::exp2(3.f + 12*unit());
            const float power = 1.24f + 1.81f*unit();
            const float hysteresis = .03f + .09f*unit();
            switch (i & 15) {
            case 0: free = -initial; break;
            case 1: free = std::nextafter(-initial, 1.f); break;
            case 2: free = 950.f * compliance - initial; break;
            case 3: free = std::nextafter(950.f*compliance-initial, 0.f); break;
            case 4: initial = 0.f; free = std::abs(offset); break;
            case 5:
                initial = .001f * std::pow(.00002f / stiffness, 1/power);
                free = initial;
                break;
            }
            if (!compare({free, initial, compliance, dt, stiffness, power, hysteresis}))
                return 1;
        }
    }
    std::printf("%llu %llu %llu %llu %llu %llu\n", samples, empty, cap, seven, stalls, saturated);
    return samples == 1000000 && empty && cap && seven && stalls && saturated ? 0 : 2;
}
