// R38a. One translation unit reads the frozen R32 strike parameters and
// modal coefficients. No calls into its integrator or sound processor.
#include "course.h"
#include "felt.h"
#include "physics/strings.cpp"
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <string>
#include <string_view>

namespace coupled {
using piano::physics::Bank;
using piano::physics::Key;

Course fromKey(const Key &key) {
    Course out;
    out.modes.reserve(96);
    for (int i = 0; i < key.count; ++i) {
        const auto &z = key.g[i];
        for (int t = 0; t < piano::physics::lanes; ++t) {
            const auto get = [&](auto value) { return piano::simd::get(value, t); };
            const double impulse = get(z.impulse);
            if (impulse == 0 && get(z.shape) == 0 && get(z.hProjection) == 0)
                continue; // Packed tail.
            auto &part = out.modes.emplace_back();
            part.strings = key.strings;
            part.loss = get(z.commonLoss);
            auto mode = [&](double c, double s, double p, double w) {
                part.modes[part.count++] = Mode(c, s, p, impulse, w);
            };
            for (int j = 0; j < key.strings; ++j)
                mode(get(z.c[j]), get(z.s[j]), get(z.shape), key.contactWeight[j]);
            mode(get(z.hc), get(z.hs), get(z.hProjection), 1.);
            if (!i && !t && key.bShape != 0)
                mode(key.bc, key.bs, key.bShape, 1.);
        }
    }
    return out;
}

struct Trial {
    int rate, midi, velocity;
    float shift, brightness;
};

struct Audit {
    int first{-1}, last{-1}, contacts{}, saturated{}, iterations{}, countForce{}, worstResidual{-1};
    double maxForce{}, impulse{}, residual{}, prediction{}, largest{}, growth{}, rise{}, sumIter{};
    double hammerError{}, wireError{}, materialError{}, wireWork{}, materialWork{}, maxCs{}, minCs{1};
    double hammerWork{}, energyError{};
    void update(int i, const mat::Root &r, double dt, double cs, double dx) {
        const double f = r.force;
        if (f > 0) {
            if (first < 0)
                first = i;
            contacts += (i == first || last + 1 != i);
            last = i;
            ++countForce;
        }
        if (std::abs(r.residual) > residual) {
            residual = std::abs(r.residual);
            worstResidual = i;
        }
        saturated += r.limited;
        iterations = std::max(iterations, r.iterations);
        sumIter += r.iterations;
        prediction = std::max(prediction, std::abs(dx));
        impulse += dt * f;
        maxForce = std::max(maxForce, f);
        maxCs = std::max(cs, maxCs);
        minCs = std::min(cs, minCs);
    }
};

template<Wire method>
void impact(Bank &bank, Model model, const Trial &t, std::ostream &csv, std::ostream &pressures) {
    auto &key = bank.keys[t.midi - 21];
    key.reset();
    key.strike(float(t.velocity), t.shift, t.brightness);
    Course string = fromKey(key);
    const Design p{key.dt, key.vh, key.felt.mass, key.stiffnessN, key.felt.power, key.felt.hysteresis};
    if (!(p.speed > 0 && p.mass > 0 && p.k > 0 && p.power > 1 && p.time() > 0))
        throw std::domain_error("Invalid incident conditions");
    Felt spring(p, model);
    const double dt = p.dt;
    const double incident = .5 * p.mass * p.speed * p.speed;
    const double ch = .5 * dt * dt / p.mass;
    const int frames = int(.025f / key.dt);
    float extra = key.extraLoss;
    Audit a;
    std::vector<double> force(frames);
    Stored z{};
    double x = 0, v = p.speed, delta = 0, potential = 0, energy = incident;
    for (int i = 0; i < frames; ++i) {
        const double d = 1.f - extra;
        extra = extra < 3.e-8f ? 0.f : extra * key.lossRetention;
        const auto free = string.predict<method>(d);
        const double gap = x + v * dt - free.position;
        const double compliance = ch + free.compliance;
        auto root = spring.solve(1000 * delta, 1000 * gap, 1000 * compliance);
        const double f = force[i] = root.force;
        const auto state = string.advance<method>(d, f);
        const double nextV = v - dt * f / p.mass;
        const double nextX = x + .5 * dt * (v + nextV);
        const double compression = nextX - state.position;
        const double u = .001 * spring.store(1000 * compression);
        const double kinetic = .5 * p.mass * nextV * nextV;
        const double e = kinetic + u + state.energy;
        if (!(f >= 0 && f <= mat::forceLimit && e >= 0 && spring.memory >= 0 &&
              std::isfinite(e + root.residual + spring.memory + compression)))
            throw std::domain_error("Invalid trajectory at " + std::to_string(i));

        const double wh = f * (nextX - x);
        const double ws = f * (state.position - z.position);
        const double wm = f * (compression - delta);
        a.hammerError = std::max(a.hammerError, std::abs(kinetic - .5 * p.mass * v * v + wh));
        a.wireError = std::max(a.wireError, state.energy - z.energy - ws);
        a.materialError = std::max(a.materialError, u - potential - wm);
        a.wireWork += ws;
        a.materialWork += wm;
        a.hammerWork += wh;
        a.energyError = std::max(a.energyError, std::abs(wh - ws - wm));
        a.growth = std::max(a.growth, e - energy);
        a.rise = std::max(a.rise, e - incident);
        a.largest = std::max(a.largest, compression);
        a.update(i, root, dt, free.compliance, compression - (gap - f * compliance));
        z = state;
        delta = compression;
        x = nextX;
        v = nextV;
        potential = u;
        energy = e;
    }
    pressures.write(reinterpret_cast<const char *>(force.data()), frames * sizeof(double));
    csv << t.rate << ',' << t.midi << ',' << t.velocity << ',' << t.shift << ',' << t.brightness
        << ',' << frames << ',' << string.modes.size() << ',' << a.first << ',' << a.last << ',' << a.contacts
        << ',' << a.countForce << ',' << a.saturated << ',' << a.iterations << ',' << a.worstResidual;
    for (double y : {dt, p.mass, p.speed, p.k, p.power, p.hysteresis, p.time(), incident, a.minCs, a.maxCs,
                     a.sumIter / frames, a.maxForce, a.impulse, a.residual, a.prediction, -v / p.speed,
                     a.largest, delta, spring.memory, potential / incident, z.energy / incident, energy / incident,
                     a.wireWork / incident, a.materialWork / incident, a.hammerWork / incident,
                     a.hammerError / incident, a.wireError / incident, a.materialError / incident,
                     a.energyError / incident, a.growth / incident, a.rise / incident})
        csv << ',' << y;
    csv << '\n';
}

template<Wire method>
void collect(Model model, std::ostream &csv, std::ostream &pressure) {
    csv << std::setprecision(17)
        << "rate,key,vel,soft,bright,frames,partials,first,last,contacts,count,limited,iterations,residual_at,"
           "dt,mass,speed,K,power,alpha,tau,initial,min_cs,max_cs,mean_iter,force,impulse,residual,"
           "dx,bounce,peak,end,memory,potential,wire,total,wire_work,felt_work,hammer_work,"
           "hammer_error,wire_error,felt_error,work_error,step,rise\n";
    for (int rate : {44100, 48000, 88200, 96000, 192000}) {
        auto bank = std::make_unique<Bank>(rate);
        if (rate == 44100) {
            for (int key = 21; key <= 108; ++key)
                for (float shift : {0.f, 1.f})
                    for (float bright : {.5f, 1.f, 1.5f})
                        for (int vel : {1, 8, 32, 76, 102, 127})
                            impact<method>(*bank, model, {rate, key, vel, shift, bright}, csv, pressure);
        } else {
            for (int key : {21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108})
                for (float shift : {0.f, 1.f})
                    for (int vel : {1, 76, 127})
                        impact<method>(*bank, model, {rate, key, vel, shift, 1.f}, csv, pressure);
        }
    }
}
} // namespace coupled

int main(int argc, char **argv) {
    using namespace coupled;
    if (argc != 5)
        return 2;
    const std::string_view a = argv[1], b = argv[2];
    if ((a != "A" && a != "B") || b.size() != 1 || b[0] < '0' || b[0] > '3')
        return 2;
    std::ofstream csv(argv[3]), pressure(argv[4], std::ios::binary);
    auto model = Model(b[0] - '0');
    if (a == "A")
        collect<Wire::translated>(model, csv, pressure);
    else
        collect<Wire::velocity>(model, csv, pressure);
    csv.close();
    pressure.close();
    return csv && pressure ? 0 : 1;
}
