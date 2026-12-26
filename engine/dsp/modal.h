#pragma once
#include "platform/simd.h"
#include <cmath>
#include <numbers>

namespace piano::dsp {
using Vec4 = __m128;
inline float sum4(Vec4 x) {
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
// Four independent rotations, summed in the original scalar order.
struct Pole {
    Vec4 x{}, v{}, s{}, c{}, weight{};
    void tune(int lane, float f, float loss, float w, float dt) {
        float r = std::exp(-loss * dt);
        simd::set(c, lane, r * std::cos(2 * std::numbers::pi_v<float> * f * dt));
        simd::set(s, lane, r * std::sin(2 * std::numbers::pi_v<float> * f * dt));
        simd::set(weight, lane, w * dt);
    }
    Vec4 run(float input) {
        Vec4 p = _mm_add_ps(v, _mm_mul_ps(_mm_set1_ps(input), weight));
        v = _mm_sub_ps(_mm_mul_ps(c, p), _mm_mul_ps(s, x));
        x = _mm_add_ps(_mm_mul_ps(s, p), _mm_mul_ps(c, x));
        return v;
    }
};
} // namespace piano::dsp
