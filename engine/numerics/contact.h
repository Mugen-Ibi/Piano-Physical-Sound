#pragma once
#include <algorithm>
#include <cmath>

namespace piano::physics {
// A compressive load F changes the free end-of-step penetration by
// -compliance * F. Lengths are in m and compliance in m/N. Spring
// strength is quoted at 1 mm. Hysteresis multiplies a speed in m/s.
struct Contact {
    float freeCompression, compression, compliance, dt;
    float stiffnessN, power, hysteresis;
};
struct ContactTrace {
    int iterations{}, stalls{};
};
template <bool trace = true>
static inline float solveContact(const Contact &input, ContactTrace &stats) {
    const auto &[freeCompression, compression, compliance, dt, stiffnessN, power, hysteresis] = input;
    if constexpr (trace)
        stats = {};
    float midpoint = .5f * (freeCompression + compression);
    float force = 0;
    if (midpoint > 0) {
        float lo = 0, hi = std::min(950.f, 2 * midpoint / compliance);
        for (int it = 0; it < 7; ++it) {
            if constexpr (trace)
                ++stats.iterations;
            float mm = 1000 * (midpoint - .5f * compliance * force);
            float rate = (freeCompression - compression - compliance * force) / dt;
            float damp = std::clamp(1 + hysteresis * rate, .18f, 1.9f);
            float spring = stiffnessN * std::pow(std::max(mm, 0.f), power);
            float residual = spring * damp - force;
            if (std::abs(residual) < .00002f)
                break;
            if (residual < 0)
                hi = force;
            else
                lo = force;
            float slope = 1 + spring * compliance *
                                  (500 * power * damp / std::max(.00001f, mm) +
                                   (damp > .18f && damp < 1.9f ? hysteresis / dt : 0.f));
            float candidate = force + residual / slope;
            if constexpr (trace)
                stats.stalls += candidate == force;
            // Rounding can put the correction on a bracket endpoint.
            // Never bisect away from that solution or a saturated load.
            if (candidate == force || hi == lo)
                break;
            if (candidate >= hi && hi == 950.f)
                force = hi;
            else
                force = candidate > lo && candidate < hi ? candidate : .5f * (lo + hi);
        }
    }
    return force;
}
static inline float solveContact(const Contact &input) {
    ContactTrace unused;
    return solveContact<false>(input, unused);
}
} // namespace piano::physics
