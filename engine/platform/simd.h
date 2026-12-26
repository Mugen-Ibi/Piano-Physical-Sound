#pragma once
#include <immintrin.h>

#if defined(_MSC_VER)
#define ATELIER_FORCE_INLINE __forceinline
#else
#define ATELIER_FORCE_INLINE inline __attribute__((always_inline))
#endif

// Scalar access is kept out of the vector recurrences. No vector type
// crosses the engine's public boundary. Do not alias a vector as float*.
namespace piano::simd {
template <class V> inline float get(const V &v, int i) noexcept {
#if defined(_MSC_VER) && !defined(__clang__)
    if constexpr (sizeof(V) == 16)
        return v.m128_f32[i];
    else
        return v.m256_f32[i];
#else
    return v[i];
#endif
}
template <class V> inline void set(V &v, int i, float value) noexcept {
#if defined(_MSC_VER) && !defined(__clang__)
    if constexpr (sizeof(V) == 16)
        v.m128_f32[i] = value;
    else
        v.m256_f32[i] = value;
#else
    v[i] = value;
#endif
}
template <class V> inline void scale(V &v, int i, float factor) noexcept {
    set(v, i, get(v, i) * factor);
}
} // namespace piano::simd
