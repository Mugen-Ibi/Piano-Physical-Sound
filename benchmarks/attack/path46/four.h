#pragma once
#include "dsp/voice_lanes.h"

namespace piano::physics {
namespace {
// Each half of the YMM register carries two stages of the original sum.
// The lower half processes a and b, the upper half processes c and d.
ATELIER_FORCE_INLINE __m128 four(V a, V b, V c, V d) {
    auto halves = [](V p, V q) {
        return add(_mm256_permute2f128_ps(p, q, 0x20), _mm256_permute2f128_ps(p, q, 0x31));
    };
    V ac = halves(a, c), bd = halves(b, d);
    V pairs = add(_mm256_shuffle_ps(ac, bd, 0x44), _mm256_shuffle_ps(ac, bd, 0xee));
    __m128 ab = _mm256_castps256_ps128(pairs), cd = _mm256_extractf128_ps(pairs, 1);
    return _mm_add_ps(_mm_shuffle_ps(ab, cd, 0x88), _mm_shuffle_ps(ab, cd, 0xdd));
}
} // namespace
} // namespace piano::physics
