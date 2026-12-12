#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <memory>
#include <numbers>

namespace piano::physics {
// Keep the helpers local to each CPU target, even when link order changes.
constexpr float pi = std::numbers::pi_v<float>;
static inline float unit(float v) {
    return std::clamp(v, 0.f, 1.f);
}
static inline float ease(float v) {
    v = unit(v);
    return v * v * (3.f - 2.f * v);
}
static inline float mix(float a, float b, float t) {
    return a + (b - a) * t;
}
template <size_t N> static inline float curve(int key, const float (&values)[N]) {
    float u = (key - 21) / 12.f;
    size_t i = std::min(size_t(u), N - 2);
    return mix(values[i], values[i + 1], unit(u - i));
}
static inline float fundamental(int k) {
    float stretch = curve(k, {-17.f, -9.f, -4.f, -1.5f, 0.f, 3.f, 10.f, 26.f, 42.f});
    return 440.f * std::exp2((k - 69 + stretch / 100.f) / 12.f);
}
static inline float stiffness(int k) {
    // Interpolate stiffness in log space, since string length changes by ratios.
    float logB = curve(k, {-8.04f, -8.87f, -8.86f, -8.35f, -7.202f, -6.27f, -5.16f, -4.28f, -3.68f});
    // The scaling law changes near the transition to plain wire.
    logB -= .28f * unit((k - 44.f) / 4.f) * unit((57.f - k) / 6.f);
    return std::exp(logB);
}
static inline float partial(float f, float b, int n) {
    return f * n * std::sqrt((1 + b * n * n) / (1 + b));
}

struct Damper {
    bool held{}, latched{}, alwaysOpen{};
    bool raised() const { return held || latched || alwaysOpen; }
};

// Chosen once on construction. Physical parameters and event processing
// remain shared between the two CPU implementations.
struct Strings {
    std::array<Damper, 88> dampers{};
    virtual ~Strings() = default;
    virtual void reset() = 0;
    virtual float strike(int key, float velocity, float soft, float brightness) = 0;
    // One value per sample, shared with the passive resonators.
    virtual void block(float *l, float *r, int n, const float *lift) = 0;
};
std::unique_ptr<Strings> makeSSE(int rate);
std::unique_ptr<Strings> makeAVX(int rate);
} // namespace piano::physics
