#pragma once
#include "platform/simd.h"

namespace piano::physics {
namespace {
#ifdef ATELIER_WIDE
using V = __m256;
constexpr int lanes = 8;
inline V add(V x, V y) {
    return _mm256_add_ps(x, y);
}
inline V sub(V x, V y) {
    return _mm256_sub_ps(x, y);
}
inline V mul(V x, V y) {
    return _mm256_mul_ps(x, y);
}
inline V divide(V x, V y) {
    return _mm256_div_ps(x, y);
}
inline V clearMask(V x, V y) {
    return _mm256_andnot_ps(x, y);
}
inline V root(V x) {
    return _mm256_sqrt_ps(x);
}
inline V zero() {
    return _mm256_setzero_ps();
}
inline V splat(float x) {
    return _mm256_set1_ps(x);
}
inline float sum(V v) {
    __m128 x = _mm_add_ps(_mm256_castps256_ps128(v), _mm256_extractf128_ps(v, 1));
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
#else
using V = __m128;
constexpr int lanes = 4;
inline V add(V x, V y) {
    return _mm_add_ps(x, y);
}
inline V sub(V x, V y) {
    return _mm_sub_ps(x, y);
}
inline V mul(V x, V y) {
    return _mm_mul_ps(x, y);
}
inline V divide(V x, V y) {
    return _mm_div_ps(x, y);
}
inline V clearMask(V x, V y) {
    return _mm_andnot_ps(x, y);
}
inline V root(V x) {
    return _mm_sqrt_ps(x);
}
inline V zero() {
    return _mm_setzero_ps();
}
inline V splat(float x) {
    return _mm_set1_ps(x);
}
inline float sum(V v) {
    __m128 x = v;
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
#endif
// The hammer feeds its result back to the strings. Accumulate its
// projections in eight fixed partial groups even on the four-lane path,
// to keep the contact calculation consistent across repeated strikes.
struct ContactSum {
    V low{}, high{};
    void accumulate(int group, V first, V second) {
        if (lanes == 4 && (group & 1))
            high = add(add(high, first), second);
        else
            low = add(add(low, first), second);
    }
};
inline float sum(const ContactSum &x) {
    if constexpr (lanes == 4)
        return sum(add(x.low, x.high));
    else
        return sum(x.low);
}
} // namespace
} // namespace piano::physics
