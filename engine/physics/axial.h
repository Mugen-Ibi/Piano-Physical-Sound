#pragma once
#include "dsp/voice_lanes.h"
#include "parameters/keyboard.h"

namespace piano::physics {
namespace {
// One-way axial response. Retain the sum frequencies of the geometric
// strain and project onto up to three longitudinal modes.
struct Axial {
    static constexpr int size = 40;
    alignas(32) float x[size + 8]{}, v[size + 8]{};
    V normal[size / lanes]{}, lateral[size / lanes]{};
    __m128 c{}, s{}, gain{}, q{}, speed{};
    int groups{};
    bool firstOnly{};
    float direct{}, scale{}, a1{}, a2{}, b0{}, z1{}, z2{};

    void init(int k, float f, float b, float length, float tension, int strings, float trim, float dt) {
        if (k >= 78)
            return;
        float ratio = curve(k, {17.1f, 15.7f, 13.9f, 13.2f, 13.f, 13.f, 13.f, 13.f, 13.f});
        // The second axial mode lies close to f13 + f15 in the low
        // bass. Relax this constraint across the winding transition.
        const float wound = 1 - ease((k - 31.f) / 10.f);
        ratio = mix(ratio, 14.08f, wound);
        // In the middle register the strongest interleaved lines cluster
        // around f6 + f7 and f7 + f8, either side of the first axial mode.
        const float mid = ease((k - 47.f) / 8.f);
        firstOnly = mid == 1;
        ratio = mix(ratio, 13.7f, mid);
        direct = 1 - .52f * mid;
        float cT = 2 * f * length;
        float ea = tension * ratio * ratio;
        scale = .041f * trim * ea / (8 * cT * cT) * strings * unit((60.f - k) / 6.f) *
                curve(k, {1.31f, 1.64f, 1.04f, .29f, 0.f, 0.f, 0.f, 0.f, 0.f});
        scale += .835f * trim * ea / (8 * cT * cT) * strings * mid * (1 - ease((k - 66.f) / 12.f));
        // Band of higher mobility under a force along the string.
        float center = 2 * pi * mix(1640.f, 3800.f, mid) * dt;
        float alpha = std::sin(center) / 3.4f;
        b0 = alpha / (1 + alpha);
        a1 = -2 * std::cos(center) / (1 + alpha);
        a2 = (1 - alpha) / (1 + alpha);
        for (int i = 0; i < size; ++i) {
            float fn = partial(f, b, i + 1);
            if (fn > 5200.f)
                break;
            // Smooth bridge response, also suppressing the low-order pairs.
            float a = fn / mix(435.f, 1500.f, mid);
            simd::set(normal[i / lanes], i % lanes, a * a / (1 + a * a) / std::sqrt(1 + b * (i + 1) * (i + 1)) / strings);
            groups = i / lanes + 1;
        }
        for (int j = 1; j <= 3; ++j) {
            float hz = f * ratio * j * (1 + .014f * std::sin(1.5f * j + .29f * k) * (1 - wound));
            if (hz > 11000.f || (j > 1 && firstOnly))
                continue;
            float angle = 2 * pi * hz * dt;
            float r = std::exp(-(44.f + .014f * hz) * dt * mix(1.f, .56f, wound));
            simd::set(s, j, r * std::sin(angle));
            simd::set(c, j, r * std::cos(angle));
            simd::set(gain, j, (j % 2 ? -1.f : 1.f) * angle / (1 + hz / 3300.f));
            if (j > 1)
                simd::scale(gain, j, 1 - mid);
            simd::scale(gain, j, 1 + .6f * (1 - ease((k - 26.f) / 5.f)));
        }
    }
    void project(int n, int strings, float share) {
        if (n > groups * lanes)
            return;
        // The normal coordinates are summed across wires, the slower
        // tangential coordinate is already shared. Project both onto a
        // single effective direction before forming quadratic products.
        int i = (n - 1) / lanes, j = (n - 1) % lanes;
        const float weight = simd::get(normal[i], j);
        simd::set(lateral[i], j, weight * strings * share);
        simd::set(normal[i], j, weight * (1 - share));
    }
    void strike(int k, float vh) {
        if (k >= 44)
            return;
        // Approximate the initial strain impulse missing from the truncated
        // modal sum. The same three modes then follow the transverse motion.
        const float impulse = 3.84f * (1 + .79f * (1 - ease((k - 23.f) / 7.f))) *
                              std::pow(.25f * vh, 1.8f) * (1 - ease((k - 35.f) / 9.f));
        speed = _mm_add_ps(speed, _mm_mul_ps(_mm_set1_ps(impulse), _mm_setr_ps(0, .45f, -1.f, .42f)));
    }
    void clear() {
        q = speed = _mm_setzero_ps();
        z1 = z2 = 0;
    }
    static inline V load(const float *src) {
#ifdef ATELIER_WIDE
        return _mm256_loadu_ps(src);
#else
        return _mm_loadu_ps(src);
#endif
    }
    static inline void store(float *dst, V value) {
#ifdef ATELIER_WIDE
        _mm256_store_ps(dst, value);
#else
        _mm_store_ps(dst, value);
#endif
    }
    template <int S> void capture(int i, V tx, V tv, V h, V hv) {
        V u = mul(tx, normal[i]), w = mul(tv, normal[i]);
        if constexpr (S == 3) {
            u = add(u, mul(h, lateral[i]));
            w = add(w, mul(hv, lateral[i]));
        }
        store(x + i * lanes, u);
        store(v + i * lanes, w);
    }
    template <bool single> ATELIER_FORCE_INLINE float run() {
        V a = zero(), b = a, d = a, e = a;
        for (int i = 0; i < groups * lanes; i += lanes) {
            V u = load(x + i), w = load(v + i);
            a = add(a, sub(mul(u, u), mul(w, w)));
            b = add(b, sub(mul(u, load(x + i + 1)), mul(w, load(v + i + 1))));
            if constexpr (!single) {
                d = add(d, sub(mul(u, load(x + i + 2)), mul(w, load(v + i + 2))));
                e = add(e, sub(mul(u, load(x + i + 3)), mul(w, load(v + i + 3))));
            }
        }
        __m128 force = _mm_setr_ps(0, sum(b), sum(d), sum(e));
        __m128 vel = _mm_add_ps(speed, _mm_mul_ps(force, gain));
        speed = _mm_sub_ps(_mm_mul_ps(vel, c), _mm_mul_ps(q, s));
        q = _mm_add_ps(_mm_mul_ps(q, c), _mm_mul_ps(vel, s));
        float forceOut = scale * (direct * sum(a) + simd::get(q, 1) + simd::get(q, 2) + simd::get(q, 3));
        float sample = b0 * forceOut + z1;
        z1 = z2 - a1 * sample;
        z2 = -b0 * forceOut - a2 * sample;
        return sample;
    }
};
} // namespace
} // namespace piano::physics
