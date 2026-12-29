#pragma once
#include "include/atelier/mechanism.h"
#include "numerics/curves.h"
#include <cmath>

namespace piano::physics {
namespace {
constexpr int firstTrichord = firstTriple;
static inline float fundamental(int k) {
    float stretch = curve(k, {-17.f, -8.f, -3.f, -.4f, 0.f, 3.f, 10.f, 26.f, 42.f});
    return 440.f * std::exp2((k - 69 + stretch / 100.f) / 12.f);
}
static inline float stiffness(int k) {
    // Log parabolas share a minimum at A1. Fit A0, A1, A2 only
    // (Galembo & Askenfelt, 1994, table 1). Leave E1 and E2 for testing.
    if (k <= 45) {
        float octaves = (k - 33.f) / 12.f;
        return 59.e-6f * std::exp((k < 33 ? .99764f : .47635f) * octaves * octaves);
    }
    float logB = curve(k, {-8.74f, -9.74f, -9.262f, -8.35f, -7.202f, -6.27f, -5.16f, -4.28f, -3.68f});
    return std::exp(logB);
}
static inline float partial(float f, float b, int n) {
    return f * n * std::sqrt((1 + b * n * n) / (1 + b));
}

// The course scale is a design choice. Only the conversion from
// tension, length, F1 and bending coefficient to effective mass
// follows from the simply supported, stiff-string dispersion law.
struct Scale {
    int k;
    float f, b, t;
    int strings;
    float tension, length, point;
    float modalMass() const {
        return tension * (1 + b) / (8 * f * f * length);
    }
};

static inline Scale scaleAt(int k) {
    float f = fundamental(k), b = stiffness(k), t = (k - 21) / 87.f;
    int strings = wireCount(k);
    float tension = curve(k, {780.f, 760.f, 710.f, 700.f, 690.f, 680.f, 660.f, 640.f, 630.f});
    float length = std::min(2.01f * std::exp(-.013f * (k - 21)), 390.f * std::pow(f, -.965f));
    float point = .137f - .051f * t * t;
    // Keep the strike fraction just short of the eighth-mode node
    // through the change from wound pairs to plain-wire unisons.
    point -= .0047f * ease((k - 53.f) / 8.f) * (1 - ease((k - 71.f) / 12.f));
    if (k < 59)
        point = mix(.1226f, point, ease((k - 56.f) / 3.f));
    return {k, f, b, t, strings, tension, length, point};
}
} // namespace
} // namespace piano::physics
