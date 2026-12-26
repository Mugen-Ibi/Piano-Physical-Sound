#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <memory>
#include <numbers>

namespace piano::physics {
// Keep the helpers local to each CPU target, even when link order changes.
constexpr float pi = std::numbers::pi_v<float>;
constexpr int firstUndamped = 89;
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

// Estimate the lever's settling time from the launch speed. Values
// above one represent travel at full clearance, not a larger gap.
// The settling interval elapses even when a key stays depressed.
static inline float damperLift(float speed) {
    return 1 + 3.f * (.5f + .5f * unit(speed / 1.7f));
}
static inline void settleDamper(float &remaining, float step, int frames) {
    for (int i = 0; i < frames && remaining > 1; ++i)
        remaining = std::max(1.f, remaining - step);
}

// The string termination and the action both use the same free fall.
// Normalized height is 1 - elapsed^2 until the rail or the strings catch it.
static inline float damperStep(int midi, float dt) {
    return dt / mix(.025f, .013f, (midi - 21) / 87.f);
}
static inline float damperHeight(float &remaining, float step, bool supported) {
    remaining = std::max(supported ? 1.f : 0.f, remaining - step);
    if (remaining > 1)
        return 1;
    return remaining * (2 - remaining);
}

// Shared closed-felt amplitude loss per sample. Wound strings take longer
// to arrest. Grade the change from wedge contact to a flat cushion.
static inline float damperLoss(int k, float dt) {
    float loss = dt * (4.6f + 4.f * ease((k - 24.f) / 10.f) + 21.f * ease((k - 38.f) / 19.f) +
                       21.f * ease((k - 43.f) / 21.f));
    return loss * (1 - .37f * ease((k - 55.f) / 9.f));
}
static inline float seatedPressure(float d) {
    return d * d * (.15f + .85f * d);
}

struct Damper {
    bool held{}, latched{}, alwaysOpen{};
    bool raised() const { return held || latched || alwaysOpen; }
};

// Common motion and the difference between the two bridges. The local
// term makes it possible to exclude a course from its own receiver force.
struct BridgeField {
    static constexpr int frames = 64;
    using Buffer = std::array<float, frames>;
    Buffer common{}, contrast{}, contact{};
    Buffer upper{}; // Unresolved bridge reaction of short strings.
    std::array<Buffer, 88> local{};
    void reset(int n) {
        std::fill_n(common.begin(), n, 0.f);
        std::fill_n(contrast.begin(), n, 0.f);
        std::fill_n(contact.begin(), n, 0.f);
        std::fill_n(upper.begin(), n, 0.f);
        for (auto &row : local)
            std::fill_n(row.begin(), n, 0.f);
    }
};

// Chosen once on construction. Physical parameters and event processing
// remain shared between the two CPU implementations.
struct Strings {
    std::array<Damper, 88> dampers{};
    BridgeField bridge{};
    virtual ~Strings() = default;
    virtual void reset() = 0;
    virtual void stopCourse(int key) = 0;
    virtual float strike(int key, float velocity, float soft, float brightness) = 0;
    // One value per sample, shared with the passive resonators. All four
    // output buffers (l, r and both bridges) must start at zero.
    // Each call processes at most BridgeField::frames samples.
    virtual void block(float *l, float *r, int n, const float *lift, float *bass, float *longBridge) = 0;
};
std::unique_ptr<Strings> makeSSE(int rate);
std::unique_ptr<Strings> makeAVX(int rate);
} // namespace piano::physics
