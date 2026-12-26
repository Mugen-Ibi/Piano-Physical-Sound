#pragma once
// R35. Experimental local constitutive law, never included by the product.
// x is the signed indentation in mm. Forces are N, stored work is N mm.
#include "solve.h"
#include <algorithm>
#include <cmath>

namespace atelier::material {
enum class Method { backward, half, split, corrected };
struct Spring {
    double x0, s0, q, threshold, k;

    Response evaluate(double x) const {
        const double s = x > 0 ? std::pow(x, q) : 0;
        const double now = std::max(0., s - threshold);
        const double last = std::max(0., s0 - threshold);
        if (last == 0 && now == 0)
            return {};
        const double dx = x - x0;
        const double tangent = now > 0 ? k * now * (s / x) : 0;
        if (dx == 0)
            return {tangent, .5 * k * ((2 * q - 1) * s - (q - 1) * threshold) * (s / x) / x};
        // Secant of the stored potential. Avoid subtracting two almost
        // identical powers when the displacement is at its turning point.
        double change = now - last;
        if (last > 0 && now > 0 && std::abs(dx) < 1.e-5 * x0)
            change = s0 * std::expm1(q * std::log1p(dx / x0));
        const double f = (k / (2 * q)) * (now + last) * (change / dx);
        // Within a smooth, active branch, cancellation also affects
        // (U'(x)-f)/dx. U''(x0+2 dx/3)/2 is accurate to O(dx^2).
        double slope = (tangent - f) / dx;
        if (last > 0 && now > 0 && std::abs(dx) < 1.e-6 * x0) {
            const double u = x0 + (2. / 3.) * dx;
            const double w = std::pow(u, q);
            slope = .5 * k * ((2 * q - 1) * w - (q - 1) * threshold) * (w / u) / u;
        }
        return {f, std::max(0., slope)};
    }

    Root solve(double freeX, double compliance) const {
        return solveLoad(*this, freeX, compliance);
    }
};

struct Law {
    double q, k, eta, h;
    Method method;
    double r, halfActive, halfFree, factor, shift;

    Law(double power, double stiffness, double strength, double timeRatio, Method scheme)
        : q(.5 * (power + 1)), k(stiffness), eta(strength), h(timeRatio), method(scheme),
          r(eta / (1 + eta)), halfActive(std::exp(-h / 2)), halfFree(std::exp(-h / (2 * (1 + eta)))) {
        if (split()) {
            const double d = method == Method::corrected ? eta * (2 * std::tanh(h * .5) / h) : eta;
            factor = 1 + d;
            shift = d / factor;
        } else {
            const double weight = method == Method::backward ? h : h * .5;
            factor = 1 + eta / (1 + weight);
            shift = eta / (1 + eta + weight);
        }
    }

    bool split() const { return method == Method::split || method == Method::corrected; }
    double compression(double x) const { return x <= 0 ? 0 : std::pow(x, q); }

    // Exact fixed-strain flow over half a time step. A recovering felt may
    // reach the target within that interval. Complete the step in contact.
    double relax(double s, double m) const {
        if (s >= r * m)
            return s + (m - s) * halfActive;
        const double free = m * halfFree;
        if (s <= r * free)
            return free;
        const double crossing = (1 + eta) * std::log((r * m) / s);
        return s + (s / r - s) * std::exp(std::min(0., crossing - h * .5));
    }

    double energy(double x, double m) const {
        const double gap = std::max(0., compression(x) - r * m);
        return k / (2 * q) * (r * m * m + (1 + eta) * gap * gap);
    }

    struct Step {
        Spring spring;
        double memory;
    };
    Step begin(double x0, double m) const {
        const double s = compression(x0);
        const double value = split() ? relax(s, m) : m;
        return {{x0, s, q, shift * value, k * factor}, value};
    }
    double commit(const Step &step, double x1) const {
        const double s = compression(x1), m = step.memory;
        return split() ? relax(s, m)
                       : std::max((m + h * s) / (1 + h), m * (1 + eta) / (1 + eta + h));
    }
};
} // namespace atelier::material
