#pragma once
#include "platform/simd.h"
#include <cmath>

namespace piano::physics {
// Four independent lanes of solveContact. Keep the scalar pow implementation
// and arithmetic order: a one-ulp difference can survive the next strike.
// Each lane owns its bracket and freezes its load on its own stopping step.
struct ContactBatch {
    using F = __m128;
    F compliance, dt, stiffness, power, hysteresis;

    F solve(F free, F compression) const {
        auto constant = [](float x) { return _mm_set1_ps(x); };
        F midpoint = _mm_mul_ps(constant(.5f), _mm_add_ps(free, compression));
        F force = constant(0), lo = force;
        F active = _mm_cmpgt_ps(midpoint, lo);
        F limit = constant(950);
        F hi = _mm_min_ps(limit, _mm_div_ps(_mm_mul_ps(constant(2), midpoint), compliance));
        F down = constant(.18f), up = constant(1.9f);
        F half = _mm_mul_ps(constant(.5f), compliance);
        F difference = _mm_sub_ps(free, compression);
        F delta = _mm_div_ps(hysteresis, dt);
        F exponent = _mm_mul_ps(constant(500), power);
        for (int it = 0; it < 7 && _mm_movemask_ps(active); ++it) {
            F mm = _mm_mul_ps(constant(1000), _mm_sub_ps(midpoint, _mm_mul_ps(half, force)));
            F rate = _mm_div_ps(_mm_sub_ps(difference, _mm_mul_ps(compliance, force)), dt);
            F damp = _mm_min_ps(up, _mm_max_ps(down, _mm_add_ps(constant(1), _mm_mul_ps(hysteresis, rate))));
            F base = _mm_blendv_ps(constant(1), _mm_max_ps(constant(0), mm), active);
            F value = _mm_setr_ps(std::pow(simd::get(base, 0), simd::get(power, 0)),
                                  std::pow(simd::get(base, 1), simd::get(power, 1)),
                                  std::pow(simd::get(base, 2), simd::get(power, 2)),
                                  std::pow(simd::get(base, 3), simd::get(power, 3)));
            F spring = _mm_mul_ps(stiffness, value);
            F residual = _mm_sub_ps(_mm_mul_ps(spring, damp), force);
            F done = _mm_cmplt_ps(_mm_andnot_ps(constant(-0.f), residual), constant(.00002f));
            active = _mm_andnot_ps(done, active);
            if (!_mm_movemask_ps(active))
                break;
            F neg = _mm_cmplt_ps(residual, constant(0));
            hi = _mm_blendv_ps(hi, force, neg);
            lo = _mm_blendv_ps(force, lo, neg);
            F interior = _mm_and_ps(_mm_cmpgt_ps(damp, down), _mm_cmplt_ps(damp, up));
            F slope0 = _mm_div_ps(_mm_mul_ps(exponent, damp), _mm_max_ps(constant(.00001f), mm));
            F slope = _mm_add_ps(constant(1), _mm_mul_ps(_mm_mul_ps(spring, compliance),
                                                         _mm_add_ps(slope0, _mm_and_ps(interior, delta))));
            F candidate = _mm_add_ps(force, _mm_div_ps(residual, slope));
            active = _mm_andnot_ps(_mm_or_ps(_mm_cmpeq_ps(candidate, force), _mm_cmpeq_ps(hi, lo)), active);
            F mid = _mm_mul_ps(constant(.5f), _mm_add_ps(lo, hi));
            F inside = _mm_and_ps(_mm_cmpgt_ps(candidate, lo), _mm_cmplt_ps(candidate, hi));
            F cap = _mm_and_ps(_mm_cmpge_ps(candidate, hi), _mm_cmpeq_ps(hi, limit));
            F next = _mm_blendv_ps(_mm_blendv_ps(mid, candidate, inside), hi, cap);
            force = _mm_blendv_ps(force, next, active);
        }
        return force;
    }
};
} // namespace piano::physics
