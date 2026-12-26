#pragma once
// R38a. Scalar independent reproduction of the measured degrees of freedom.
// No output pickup, empirical sound colour, audio IO or sample-rate conversion.
#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>
#include <vector>

namespace coupled {
enum class Wire { translated, velocity };
struct Mode {
    double c, s, radius, mass, p, equilibrium;
    double gx{}, gv{}, x{}, v{}, freeX{}, freeV{};

    Mode() = default;
    Mode(double cosine, double sine, double projection, double impulse, double w)
        : c(cosine), s(sine), radius(std::hypot(c, s)) {
        const double theta = std::atan2(s, c);
        if (!(theta > 0 && radius > 0 && radius <= 1 && projection != 0 && impulse != 0))
            throw std::domain_error("Invalid coupling or oscillator");
        mass = theta * projection / impulse;
        if (!(mass > 0 && std::isfinite(mass)))
            throw std::domain_error("Invalid metric");
        p = w * projection;
        equilibrium = w * impulse / theta;
        // Exact half-angle value avoids cancellation for bass fundamentals.
        gx = equilibrium * (2 * std::pow(std::sin(.5 * theta), 2));
        gv = equilibrium * (s / radius);
    }
    double twiceEnergy() const { return mass * (x * x + v * v); }
};

struct Estimate {
    double position{}, compliance{};
};
struct Stored {
    double position{}, energy{};
};

struct Partial {
    // First S are vertical, the rest lateral and (if present) secondary.
    std::array<Mode, 5> modes{};
    int strings{}, count{};
    double loss{};

    template<Wire method>
    void prepare(double d, Estimate &est) {
        if (!(d > 0 && d <= 1))
            throw std::domain_error("Invalid decay");
        double a = 0, b = 0, ex = 0, ev = 0;
        if constexpr (method == Wire::translated) {
            // All four projections share the same L. Precompute the
            // two leakage terms of R*B inside each partial.
            for (int j = 0; j < count; ++j) {
                auto &q = modes[j];
                q.freeX = q.c * q.x + q.s * q.v;
                q.freeV = q.c * q.v - q.s * q.x;
                if (j < strings) {
                    a += q.freeX;
                    b += q.freeV;
                    ex += q.c * q.equilibrium;
                    ev -= q.s * q.equilibrium;
                }
            }
            for (int j = 0; j < count; ++j) {
                auto &q = modes[j];
                const double l = j < strings ? loss : 0.;
                q.freeX = d * (q.freeX - l * a);
                q.freeV = d * (q.freeV - l * b);
                q.gx = ((1 - q.c) + (1 - d) * q.c) * q.equilibrium + (d * l) * ex;
                q.gv = d * (q.s * q.equilibrium + l * ev);
                est.position += q.p * q.freeX;
                est.compliance += q.p * q.gx;
            }
        } else {
            for (int j = 0; j < strings; ++j)
                a += modes[j].radius * modes[j].v;
            for (int j = 0; j < count; ++j) {
                auto &q = modes[j];
                const double v = d * (q.radius * q.v - (j < strings ? loss * a : 0.));
                q.freeX = (q.c * q.x + q.s * v) / q.radius;
                q.freeV = (q.c * v - q.s * q.x) / q.radius;
                est.position += q.p * q.freeX;
                est.compliance += q.p * q.gx;
            }
        }
    }

    template<Wire method>
    void advance(double d, double force, Stored &out) {
        double common = 0;
        if constexpr (method == Wire::velocity) {
            for (int j = 0; j < strings; ++j) {
                const auto &q = modes[j];
                common += q.radius * (q.freeV + q.gv * force);
            }
            common *= loss;
        }
        for (int j = 0; j < count; ++j) {
            auto &q = modes[j];
            q.x = q.freeX + q.gx * force;
            q.v = q.freeV + q.gv * force;
            if constexpr (method == Wire::velocity)
                q.v = d * (q.radius * q.v - (j < strings ? common : 0.));
            out.position += q.p * q.x;
            out.energy += .5 * q.twiceEnergy();
        }
    }
};

struct Course {
    std::vector<Partial> modes;

    template<Wire method> Estimate predict(double d) {
        Estimate e;
        for (auto &part : modes)
            part.prepare<method>(d, e);
        if (!(e.compliance > 0 && std::isfinite(e.compliance) && std::isfinite(e.position)))
            throw std::domain_error("Invalid prediction");
        return e;
    }
    template<Wire method> Stored advance(double d, double f) {
        Stored z;
        for (auto &part : modes)
            part.advance<method>(d, f, z);
        return z;
    }
};
} // namespace coupled
