#pragma once
#include <cmath>
#include <numbers>

namespace piano::dsp {
// Prewarped one-pole section, with a trapezoidal integrator.
// Each state belongs to a single channel of a single signal path.
inline float coefficient(int rate, float f) {
    const float t = std::tan(std::numbers::pi_v<float> * f / rate);
    return t / (1 + t);
}
inline float lowpass(float x, float a, float &state) {
    const float v = (x - state) * a;
    const float y = v + state;
    state = v + y;
    return y;
}
} // namespace piano::dsp
