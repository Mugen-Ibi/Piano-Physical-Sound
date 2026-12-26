// Compare constitutive laws without string motion, pickup, or recorded audio.
#include "hammer.h"
#include "numerics/contact.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
#include <fstream>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
using namespace atelier::material;
using namespace piano::physics;

Root original(double free, double x, double compliance, double dt, const HammerDesign &d) {
    const Contact c{float(free * .001), float(x * .001), float(compliance * .001),
                    float(dt), d.hardness, d.power, d.hysteresis};
    ContactTrace tape;
    const double f = solveContact(c, tape);
    const double end = free - compliance * f;
    const double rate = .001 * (end - x) / dt;
    const double exact = d.hardness * std::pow(std::max(0., .5 * (end + x)), d.power)
                         * std::clamp(1 + d.hysteresis * rate, .18, 1.9);
    return {f, exact - f, tape.iterations, f >= forceLimit};
}

void impact(std::ostream &raw, int key, double speed, int fs, int scheme, double eta, double gamma) {
    const auto scale = scaleAt(key);
    const HammerDesign d = hammerDesign(key, scale.t, scale.f);
    const double p = d.power, dt = 1. / fs, kg = d.mass, c = 1000 * gamma * dt * dt / kg;
    const double length = std::pow(500 * (p + 1) * kg / d.hardness, 1 / (p + 1));
    const double tau = eta == 0 ? dt : d.hysteresis * length / (500 * (p + 1) * eta);
    const Law law(p, d.hardness, eta, dt / tau, Method(std::max(0, scheme)));
    double x = 0, memory = 0, v = speed, forceMax = 0, peakX = 0, lastX = 0;
    double sum = 0, residual = 0, energyRise = 0, pressureMin = forceLimit, lastImpulse = 0;
    const double initial = 500 * kg * speed * speed;
    double previous = initial;
    int iterations = 0, total = 0, limited = 0, first = -1, last = -1, count = 0;
    for (int i = 0; i < fs / 20; ++i) {
        const auto a = law.begin(x, memory);
        const double free = x + 1000 * dt * v;
        const auto z = scheme == -1 ? original(free, x, c, dt, d) : a.spring.solve(free, c);
        x = free - c * z.force;
        v -= dt * z.force / kg;
        memory = law.commit(a, x);
        const double mechanical = 500 * kg * v * v + law.energy(x, memory);
        if (!std::isfinite(mechanical + z.residual + z.force + memory) || memory < 0)
            throw std::runtime_error("invalid material state");
        energyRise = std::max(energyRise, (mechanical - previous) / initial);
        previous = mechanical;
        raw.write(reinterpret_cast<const char *>(&z.force), sizeof(double));
        ++count;
        limited += z.limited;
        iterations = std::max(iterations, z.iterations);
        total += z.iterations;
        residual = std::max(residual, std::abs(z.residual));
        sum += dt * z.force;
        forceMax = std::max(forceMax, z.force);
        pressureMin = std::min(pressureMin, z.force);
        peakX = std::max(peakX, x);
        if (z.force > 0) {
            if (first < 0)
                first = i;
            last = i;
            lastX = x;
            lastImpulse = sum;
        }
        if (x <= 0 && v < 0)
            break;
    }
    // A small initial load can be below the original solver's absolute
    // tolerance. Retain the leading zero samples for the waveform comparison.
    if (first < 0 || last < first || lastImpulse != sum || v >= 0 || x > 0)
        throw std::runtime_error("rigid collision unfinished");
    std::cout << key << ',' << speed << ',' << fs << ',' << scheme << ',' << eta << ',' << gamma << ','
              << tau << ',' << kg << ',' << p << ',' << d.hardness << ',' << d.hysteresis << ',' << count << ','
              << -v / speed << ',' << forceMax << ',' << pressureMin << ',' << sum << ',' << dt * (last - first + 1)
              << ',' << peakX << ',' << lastX << ',' << energyRise << ',' << limited << ',' << residual << ','
              << iterations << ',' << double(total) / count << ',' << first << ',' << last << '\n';
}

// These traces deliberately include free recovery, recontact, a nearly
// stationary interval, large excursions and periods much shorter than dt.
void probe() {
    std::cout << "scheme,h,eta,p,step,x0,x1,m0,m1,t0,t1,force,slope,stored_change\n";
    for (int scheme = 0; scheme < 4; ++scheme)
        for (double h : {1.e-6, .03, 1., 13., 1.e5})
            for (double eta : {.1, 1., 10.})
                for (double p : {1.24, 2.35, 3.05}) {
                    const Law material(p, 100, eta, h, Method(scheme));
                    double x0 = 0, m = 0;
                    int i = 0;
                    for (double x : {.2, .8, .8, .8 + 1.e-12, .62, .32, .12, .03, 0., -.1, -.04, .13,
                                     .4, .45, .45 - 1.e-12, .45, .34, .16, .07, .13, .48, 0., 0.}) {
                        const auto a = material.begin(x0, m);
                        const auto r = a.spring.evaluate(x);
                        const double end = material.commit(a, x);
                        const double delta = material.energy(x, end) - material.energy(x0, m);
                        std::cout << scheme << ',' << h << ',' << eta << ',' << p << ',' << i++ << ',' << x0
                                  << ',' << x << ',' << m << ',' << end << ',' << a.spring.threshold << ','
                                  << a.spring.k << ',' << r.force << ',' << r.slope << ',' << delta << '\n';
                        x0 = x;
                        m = end;
                    }
                }
}
void sweep() {
    std::cout << "scheme,cases,early,free,negative_step,largest_gain,derivative_error,elastic_error\n";
    for (int scheme = 0; scheme < 4; ++scheme) {
        int cases = 0, early = 0, free = 0;
        double decrease = 0, gain = 0, derivative = 0, elastic = 0;
        for (double h : {1.e-6, .03, 1., 13., 1.e5})
            for (double eta : {0., .1, 1., 10.})
                for (double p : {1.24, 2.35, 3.05}) {
                    const Law a(p, 100, eta, h, Method(scheme));
                    for (double m : {0., .5, 1.})
                        for (double x0 : {-.2, 0., .1, .25, .7, 1.}) {
                            const auto state = a.begin(x0, m);
                            const auto &spring = state.spring;
                            double prev = 0;
                            for (int i = -10; i <= 70; ++i) {
                                const double end = .02 * i;
                                const auto z = spring.evaluate(end);
                                const double after = a.commit(state, end);
                                const double delta = a.energy(end, after) - a.energy(x0, m);
                                if (!std::isfinite(z.force + z.slope + after + delta) || z.force < 0 ||
                                    z.slope < 0 || after < 0)
                                    throw std::runtime_error("invalid trial load or state");
                                ++cases;
                                if (a.compression(x0) < a.r * m && a.compression(end) < a.r * m) {
                                    ++free;
                                    early += z.force > 0;
                                }
                                gain = std::max(gain, delta - z.force * (end - x0));
                                decrease = std::max(decrease, prev - z.force);
                                prev = z.force;
                                if (eta == 0 && end > 0)
                                    elastic = std::max(elastic, std::abs(a.begin(end, m).spring.evaluate(end).force
                                                        - 100 * std::pow(end, p)));
                                // Test smooth intervals, excluding one-sided junctions.
                                const double eps = 1.e-6;
                                if (end <= 0 || std::abs(a.compression(end) - spring.threshold) < 1.e-4)
                                    continue;
                                const double central = (spring.evaluate(end + eps).force -
                                                        spring.evaluate(end - eps).force) / (2 * eps);
                                derivative = std::max(derivative, std::abs(central - z.slope) / (1 + z.slope));
                            }
                        }
                }
        std::cout << scheme << ',' << cases << ',' << early << ',' << free << ',' << decrease << ','
                  << gain << ',' << derivative << ',' << elastic << '\n';
    }
}
} // namespace

int main(int argc, char **argv) try {
    std::cout << std::setprecision(17);
    if (argc == 1) {
        probe();
        return std::cout.good() ? 0 : 1;
    }
    if (argc != 2)
        return 2;
    if (std::string_view(argv[1]) == "--sweep") {
        sweep();
        return std::cout.good() ? 0 : 1;
    }
    std::ofstream raw(argv[1], std::ios::binary);
    raw.exceptions(std::ios_base::failbit | std::ios_base::badbit);
    std::cout << "key,speed,rate,scheme,eta,gamma,tau,mass,power,K,alpha,count,restitution,force,min_force,"
                 "impulse,duration,peak_mm,end_mm,energy_gain,limited,residual,iterations,average,first,last\n";
    for (int k : {21, 33, 45, 50, 60, 69, 72, 76, 84, 96, 108})
        for (double v : {.15, 1., 4.})
            for (int fs : {44100, 48000, 88200, 96000, 192000}) {
                impact(raw, k, v, fs, -1, 0, 1.);
                for (int i = 0; i < 4; ++i)
                    for (double eta : {.1, 1., 10.})
                        for (double gamma : {.5, 1.})
                            impact(raw, k, v, fs, i, eta, gamma);
            }
    raw.close();
    return std::cout.good() ? 0 : 1;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
