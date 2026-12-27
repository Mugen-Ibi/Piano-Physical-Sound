// R38c, diagnostic only. Inspect the real experimental Key::step memories,
// including actual rounding at the feedback boundary. No injected probe code.
#include "physics/strings.cpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
using namespace piano::physics;
using piano::simd::get;
struct Point {
    double energy{}, position{};
};

struct Observer {
    struct Mode {
        int group, lane, channel;
        double mass, p;
    };
    std::vector<Mode> modes;
    explicit Observer(const Key &k) {
        for (int i = 0; i < k.count; ++i)
            for (int n = 0; n < lanes; ++n) {
                const auto &z = k.g[i];
                const double a = get(z.impulse, n);
                auto addMode = [&](int j, double c, double s, double p, double w) {
                    if (!a && !p)
                        return;
                    double mass = p * std::atan2(s, c) / a;
                    if (!(mass > 0 && std::isfinite(mass)))
                        throw std::runtime_error("modal mass");
                    modes.push_back({i,n,j,mass,p*w});
                };
                for (int j = 0; j < k.strings; ++j)
                    addMode(j, get(z.c[j], n), get(z.s[j], n), get(z.shape,n), k.contactWeight[j]);
                addMode(3, get(z.hc,n), get(z.hs,n), get(z.hProjection,n), 1.);
                if (i == 0 && n == 0 && k.bShape != 0)
                    addMode(4, k.bc, k.bs, k.bShape, 1.);
            }
    }
    Point getState(const Key &k) const {
        Point r;
        for (const auto &m : modes) {
            const auto &z = k.g[m.group];
            const int j = m.channel, n = m.lane;
            const double x = j < 3 ? get(z.x[j],n) : j == 3 ? get(z.hx,n) : k.bx;
            const double v = j < 3 ? get(z.v[j],n) : j == 3 ? get(z.hv,n) : k.bv;
            r.position += x * m.p;
            r.energy += .5 * m.mass * (x*x + v*v);
        }
        return r;
    }
};

// Instantaneous energy in J evaluated at the independently projected
// indentation. Static and hereditary laws both use the physical eta.
double stored(const Key &k, double compression, double memory) {
    const double q = (1. + k.felt.power) / 2;
    const double s = std::pow(std::max(0., 1000 * compression), q);
    const double eta = k.material.law.eta;
    const double r = eta / (1 + eta);
    const double a = std::max(0., s - r * memory);
    return .001 * k.stiffnessN / (2 * q) * (r * memory * memory + (1 + eta) * a * a);
}

struct Maximum {
    double value{};
    int index{-1};
    void observe(double x, int i) {
        if (!std::isfinite(x))
            throw std::runtime_error("non-finite measure");
        if (x > value)
            value = x, index = i;
    }
};

struct Audit {
    Maximum hammer, wire, felt, work, step, rise, position, projection, residual, rounded, actual, gap;
    int limited{}, iterations{}, contacts{}, active{}, first{-1}, last{-1}, freeGain{};
    double impulse{}, peak{}, transfer{}, heat{}, memory{}, minC{1.}, end{}, initial{};
};

template<int S>
void advance(Key &k, float d, bool impact) {
    float load = 0, upper = 0;
    if (impact)
        k.step<S,true>(d, load, upper);
    else
        k.step<S,false>(d, load, upper);
}

void run(Bank &bank, std::ostream &table, std::ostream &raw, int rate, int key, int velocity, float shift,
         float bright) {
    Key &k = bank.keys[key - 21];
    k.reset();
    k.strike(float(velocity), shift, bright);
    Observer observe(k);
    Audit a;
    double v = k.strikeV, x = k.strikeX, h = k.dt, m = k.felt.mass;
    auto z = observe.getState(k);
    double u = 0, delta = x - z.position;
    const double e0 = .5 * m * v * v, speed = v;
    double energy = e0;
    if (delta != 0 || z.energy != 0 || !(e0 > 0))
        throw std::logic_error("not a static strike");
    const int frames = int(.025f / k.dt);
    std::vector<double> forces(frames);
    for (int i = 0; i < frames; ++i) {
        const float d = k.extraLoss;
        k.extraLoss = d < 3.e-8f ? 0.f : d * k.lossRetention;
        const bool impact = k.contact != 0;
        switch (k.strings) {
        case 1: advance<1>(k,d,impact); break;
        case 2: advance<2>(k,d,impact); break;
        case 3: advance<3>(k,d,impact); break;
        default: throw std::logic_error("strings");
        }
        const double f = forces[i] = impact ? float(k.reaction38.force) : 0.;
        if (!(f >= 0 && f <= 950.))
            throw std::logic_error("force out of range");
        auto next = observe.getState(k);
        double x1 = impact ? k.strikeX : x + h * v;
        double v1 = impact ? k.strikeV : v;
        const double actual = x1 - next.position;
        // After retirement, propagate ballistic position only for audit.
        // Account separately for any potential that the engine discards.
        const double w = impact ? stored(k, actual, k.material.memory) : 0.;
        const double kinetic = .5 * m * v1 * v1;
        const double e = kinetic + next.energy + w;
        const double work = f * (next.position - z.position);
        const double spring = f * (actual - delta);
        a.hammer.observe(std::abs(kinetic - .5*m*v*v + f*(x1-x)) / e0, i);
        a.wire.observe((next.energy - z.energy - work) / e0, i);
        a.felt.observe((w - u - spring) / e0, i);
        a.work.observe(std::abs(f*(x1-x) - work - spring) / e0, i);
        a.step.observe((e - energy) / e0, i);
        a.rise.observe((e - e0) / e0, i);
        a.impulse += f*h;
        a.peak = std::max(f, a.peak);
        a.transfer += work;
        a.heat += spring;
        if (f > 0) {
            if (a.first == -1)
                a.first = i;
            a.contacts += (a.first == i || a.last + 1 != i);
            a.last = i;
        }
        if (impact) {
            ++a.active;
            const double predicted = k.free38 - f*k.compliance38;
            a.position.observe(std::abs(actual - predicted), i);
            a.projection.observe(std::abs(actual - k.gap38), i);
            a.residual.observe(std::abs(k.reaction38.residual), i);
            a.iterations = std::max(a.iterations, k.reaction38.iterations);
            a.limited += k.reaction38.limited;
            a.minC = std::min(a.minC, k.compliance38 - .5*h*h/m);
            auto error = [&](double value) {
                const auto &p = k.material;
                const auto &base = p.pending.spring;
                auto load = transport::material == coupled::Model::secant
                            ? coupled::RateLaw{base, false, p.rate}.evaluate(1000 * value)
                            : base.evaluate(1000 * value);
                return std::abs(load.force - f);
            };
            a.rounded.observe(error(predicted), i);
            a.actual.observe(error(actual), i);
            a.end = actual;
            a.memory = w;
        } else {
            a.gap.observe(actual, i);
            a.freeGain += e - energy > 1.e-8 * e0;
        }
        z = next;
        u = w;
        energy = e;
        v = v1;
        x = x1;
        delta = actual;
    }
    raw.write(reinterpret_cast<const char *>(forces.data()), frames * sizeof(double));
    table << rate << ',' << key << ',' << velocity << ',' << shift << ',' << bright << ',' << frames
          << ',' << a.active << ',' << a.first << ',' << a.last << ',' << a.contacts << ',' << a.limited
          << ',' << a.iterations << ',' << a.freeGain;
    for (double y : {speed, h, m, double(k.stiffnessN), double(k.felt.power), double(k.felt.hysteresis),
                    e0, a.minC, a.peak, a.impulse, -v/speed, energy/e0, a.transfer/e0, a.heat/e0, a.end, a.memory/e0})
        table << ',' << y;
    for (const auto &y : {a.hammer, a.wire, a.felt, a.work, a.step, a.rise, a.position, a.projection, a.residual,
                          a.rounded, a.actual, a.gap})
        table << ',' << y.value << ',' << y.index;
    table << '\n';
}
}

int main(int argc, char **argv) {
    if (argc != 3)
        return 2;
    std::ofstream table(argv[1]), raw(argv[2], std::ios::binary);
    table << std::setprecision(17) << "rate,key,vel,soft,bright,frames,active,first,last,contacts,limited,"
          << "iterations,free_gain,speed,dt,mass,K,power,alpha,initial,min_cs,force,impulse,bounce,total,"
          << "wire_work,felt_work,end,potential";
    for (auto name : {"hammer_error","wire_error","felt_error","work_error","step","rise","dx","projection","residual",
                      "rounded","actual","gap"})
        table << ',' << name << ',' << name << "_at";
    table << '\n';
    for (int rate : {44100,48000,88200,96000,192000}) {
        auto bank = std::make_unique<Bank>(rate);
        int k, vel;
        float shift, bright;
        int count;
        if (!(std::cin >> count) || count < 1)
            return 3;
        for (int i = 0; i < count; ++i) {
            if (!(std::cin >> k >> vel >> shift >> bright) || k<21 || k>108 || vel<1 || vel>127)
                return 4;
            run(*bank,table,raw,rate,k,vel,shift,bright);
        }
    }
    table.close();
    raw.close();
    return table && raw ? 0 : 1;
}
