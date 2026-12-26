#pragma once
#include "../material/hammer.h"

namespace coupled {
namespace mat = atelier::material;
enum class Model { midpoint, secant, half, corrected };

struct Design {
    double dt, speed, mass, k, power, hysteresis;
    double time() const {
        const double reference = std::pow(500 * (power + 1) * mass / k, 1 / (power + 1));
        return hysteresis * reference / (500 * (power + 1));
    }
};

// Includes the same clipped velocity multiplier as contact.h. The material
// potential in the nonhereditary cases is the static spring, even when
// using the original midpoint force. Units in this class are mm and N.
struct RateLaw {
    mat::Spring elastic;
    bool midpoint;
    double rate;

    mat::Response evaluate(double x) const {
        const double d = 1 + rate * (x - elastic.x0);
        const double multiplier = std::clamp(d, .18, 1.9);
        mat::Response base{};
        if (midpoint) {
            const double t = .5 * (x + elastic.x0);
            if (t <= 0)
                return {};
            const double power = 2 * elastic.q - 1;
            base.force = elastic.k * std::pow(t, power);
            base.slope = .5 * power * base.force / t;
        } else {
            base = elastic.evaluate(x);
        }
        return {multiplier * base.force, multiplier * base.slope +
                                         (d > .18 && d < 1.9 ? rate * base.force : 0.)};
    }
};

struct Felt {
    mat::Law law;
    Model model;
    double rate, memory{};
    mat::Law::Step pending{};
    Felt(const Design &p, Model choice)
        : law(p.power, p.k, choice < Model::half ? 0. : 1., p.dt / p.time(),
              choice == Model::corrected ? mat::Method::corrected : mat::Method::half),
          model(choice), rate(.001 * p.hysteresis / p.dt) {}

    mat::Root solve(double x, double freeX, double compliance) {
        pending = law.begin(x, memory);
        if (model < Model::half)
            return mat::solveLoad(RateLaw{pending.spring, model == Model::midpoint, rate}, freeX, compliance);
        return pending.spring.solve(freeX, compliance);
    }
    double store(double x) {
        if (model >= Model::half)
            memory = law.commit(pending, x);
        return law.energy(x, memory);
    }
};
} // namespace coupled
