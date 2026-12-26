#pragma once
#include "solve.h"
#include <algorithm>
#include <cmath>

// R36. Use a history of x^p in the published compression law, with a
// unilateral extension after loss of contact. All lengths in mm.
namespace atelier::material {
struct HereditarySpring {
    double start, power, k, threshold, gap;

    // Average of u^p - lo^p over [lo,hi]. Scale by hi so that every
    // argument of pow is within [0,1]. Use the integral of the Taylor
    // polynomial when direct subtraction loses precision.
    double excess(double lo, double hi) const {
        const double r = (hi-lo)/hi;
        if (r < .001) {
            // coefficient (-1)^(j+1) binom(p,j) j/(j+1)
            double sum = 0., term = 1.;
            for (int j = 1; j <= 6; ++j) {
                term *= -r * (power-(j-1)) / j;
                sum -= term * j / (j+1);
            }
            return std::pow(hi, power)*sum;
        }
        const double ends = std::pow(lo / hi, power);
        return std::pow(hi, power)*((1 - (lo/hi)*ends)/((power+1)*r) - ends);
    }

    Response evaluate(double end) const {
        const double hi = std::max(start, end);
        if (hi <= gap)
            return {};
        const double dx = end-start;
        if (dx == 0)
            return {k * std::max(0., std::pow(end, power) - threshold),
                    .5 * k * power * std::pow(end, power-1)};
        // Integrate the derivative of the reduced convex potential only
        // on its loaded segment. The denominator is the FULL displacement.
        const double lo = std::max(gap, std::min(start, end));
        const double left = lo == gap ? 0. : std::max(0., std::pow(lo, power)-threshold);
        const double f = k * (hi-lo)/std::abs(dx) * (left + excess(lo, hi));
        const double tangent = end <= gap ? 0. : k * std::max(0., std::pow(end, power)-threshold);
        double slope = (tangent-f)/dx;
        if (lo > gap && std::abs(dx) < 1.e-5 * hi)
            slope = .5 * k * power * std::pow(start+(2./3.)*dx, power-1);
        return {f, std::max(0., slope)};
    }
};

struct Hereditary {
    double power, coefficient, epsilon, h, delta, blend;
    Hereditary(double p, double f0, double e, double ratio, bool half)
        : power(p), coefficient(f0), epsilon(e), h(ratio), delta(1-e),
          blend(epsilon / (1 + (half ? h*.5 : h))) {}

    double s(double x) const { return x > 0 ? std::pow(x, power) : 0.; }

    HereditarySpring begin(double x, double m) const {
        const double t = blend * m / (delta + blend);
        return {x, power, coefficient*(delta+blend), t, t > 0 ? std::pow(t, 1/power) : 0.};
    }
    double commit(double m, double x) const {
        return std::max((m+h*s(x))/(1+h), m/(1+delta*h));
    }
    double energy(double x, double m) const {
        const double z = std::max(s(x), epsilon*m);
        const double y = z == 0 ? 0 : std::pow(z, 1/power);
        return coefficient * ((z*y + epsilon*power*m*std::pow(m, 1/power))/(power+1) - epsilon*m*y);
    }
};
} // namespace atelier::material
