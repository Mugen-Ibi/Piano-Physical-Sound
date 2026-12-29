// Byte copies avoid aliasing a C++ object as an unrelated struct.
#pragma once
#include "abi.h"
#include <immintrin.h>
#include <string.h>

typedef __m256 W;
static __forceinline W pairOf(const Job *j, int field) {
    __m128 low, high;
    memcpy(&low, j->lo + 16 * field, 16);
    memcpy(&high, j->hi + 16 * field, 16);
    return _mm256_insertf128_ps(_mm256_castps128_ps256(low), high, 1);
}

static __forceinline void split(const Job *j, int field, W value) {
    __m128 low = _mm256_castps256_ps128(value), high = _mm256_extractf128_ps(value, 1);
    memcpy(j->lo + 16 * field, &low, 16);
    memcpy(j->hi + 16 * field, &high, 16);
}
