#pragma once
#include <cmath>

// Shared bounded solve for a monotone material load F = f(xFree - C F).
// x is measured in mm, C in mm/N. Saturation is recorded, never masked.
namespace atelier::material {
constexpr int steps = 12;
constexpr double forceLimit = 950.;

struct Response {
    double force, slope; // slope of the averaged force with respect to the new x
};

struct Root {
    double force, residual;
    int iterations;
    bool limited;
};

template<class Force>
inline Root solveLoad(const Force &load, double freeX, double compliance) {
    // The old compressed endpoint can still give a positive secant
    // when the free endpoint is outside the material.
    double lo = 0, hi = forceLimit, f = 0;
    for (int it = 1; it <= steps; ++it) {
        const auto y = load.evaluate(freeX - compliance * f);
        const double residual = y.force - f;
        if (std::abs(residual) < 1.e-10 || it == steps || (f == forceLimit && residual >= 0))
            return {f, residual, it, f >= forceLimit};
        if (residual > 0)
            lo = f;
        else
            hi = f;
        const double next = f + residual / (1 + compliance * y.slope);
        if (next == f)
            return {f, residual, it, f >= forceLimit};
        if (next >= forceLimit && hi == forceLimit)
            f = forceLimit;
        else
            f = next > lo && next < hi ? next : .5 * (lo + hi);
    }
    return {}; // unreachable
}
} // namespace atelier::material
