// C17 translation of the unilateral solve inside A0 Key::hammer.
#include "abi.h"
#include <math.h>

float hammer(float freeCompression, float compression, float compliance, float dt,
             float hysteresis, float stiffnessN, float power) {
    float midpoint = .5f * (freeCompression + compression);
    float force = 0;
    if (midpoint > 0) {
        float limit = 2 * midpoint / compliance;
        float lo = 0, hi = limit < 950.f ? limit : 950.f;
        for (int it = 0; it < 7; ++it) {
            float mm = 1000 * (midpoint - .5f * compliance * force);
            float rate = (freeCompression - compression - compliance * force) / dt;
            float d = 1 + hysteresis * rate;
            float damp = d < .18f ? .18f : d > 1.9f ? 1.9f : d;
            float spring = stiffnessN * powf(mm < 0 ? 0.f : mm, power);
            float residual = spring * damp - force;
            if (fabsf(residual) < .00002f)
                break;
            if (residual < 0)
                hi = force;
            else
                lo = force;
            float slope = 1 + spring * compliance *
                                  (500 * power * damp / (mm > .00001f ? mm : .00001f) +
                                   (damp > .18f && damp < 1.9f ? hysteresis / dt : 0.f));
            float candidate = force + residual / slope;
            if (candidate == force || hi == lo)
                break;
            if (candidate >= hi && hi == 950.f)
                force = hi;
            else
                force = candidate > lo && candidate < hi ? candidate : .5f * (lo + hi);
        }
    }
    return force;
}
