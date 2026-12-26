#pragma once
#include "dsp/filters.h"
#include <cmath>

namespace piano::acoustics {
// A common long-wavelength pressure and a more directional upper field.
// Each input has its own integrator states. The two branches of the low
// crossover are phase matched (negative squared low-pass, squared high-pass).
struct Pickup {
    struct Channel {
        float low1{}, low2{}, lower{}, upper{};
    } common, difference;
    float near1{}, near2{};
    float crossover, lowerEdge, upperEdge, offAxis;
    explicit Pickup(int rate) {
        auto coeff = [rate](float f) { return dsp::coefficient(rate, f); };
        crossover = coeff(225.f);
        lowerEdge = coeff(530.f);
        upperEdge = coeff(1340.f);
        offAxis = coeff(2400.f);
    }
    void reset() {
        common = difference = {};
        near1 = near2 = 0;
    }
    float split(float x, Channel &ch, float trim) const {
        const float low = dsp::lowpass(x, crossover, ch.low1);
        return (x - 2 * low) - trim * dsp::lowpass(low, crossover, ch.low2);
    }
    float band(float x, Channel &ch) const {
        return dsp::lowpass(x - dsp::lowpass(x, lowerEdge, ch.lower), upperEdge, ch.upper);
    }
    void project(float &left, float &right) {
        const float m = split(.5f * (left + right), common, .385f);
        const float s = split(.5f * (left - right), difference, -.88f);
        const float h = m - dsp::lowpass(m, offAxis, near1);
        const float oblique = h - dsp::lowpass(h, offAxis, near2);
        const float mid = m - .135f * band(m, common);
        const float width = s + .455f * band(s, difference) + .15f * oblique;
        left = mid + width;
        right = mid - width;
    }
};
inline float limit(float a) {
    float x = std::abs(a);
    return x < .68f ? a : std::copysign(.68f + .31f * (x - .68f) / (.31f + x - .68f), a);
}
} // namespace piano::acoustics
