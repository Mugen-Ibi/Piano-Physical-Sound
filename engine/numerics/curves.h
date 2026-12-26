#pragma once
#include <algorithm>
#include <cstddef>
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
template <std::size_t N> static inline float curve(int key, const float (&values)[N]) {
    float u = (key - 21) / 12.f;
    std::size_t i = std::min(std::size_t(u), N - 2);
    return mix(values[i], values[i + 1], unit(u - i));
}
} // namespace piano::physics
