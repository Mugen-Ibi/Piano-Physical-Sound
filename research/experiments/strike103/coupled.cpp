// R103. Only this translation unit substitutes an alternative strike
// position. Use the actual model for force, feedback, and the free tail.
#include "parameters/keyboard.h"
namespace piano::physics {
namespace {
bool closeToCapo{};
Scale diagnosticScale(int key) {
    auto s = scaleAt(key);
    if (closeToCapo)
        s.point = mix(s.point, 1.f / 16, ease((key - 81.f) / 15));
    return s;
}
}
}
#define scaleAt diagnosticScale
#include "physics/strings.cpp"
#undef scaleAt
#include <complex>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numbers>
#include <stdexcept>

namespace piano::physics {
namespace {
static_assert(lanes == 4);
struct Law {
    float power{}, loss{}, factor{}, exponent{};
};

double radius(const Key &k) {
    const Group &z = k.g[0];
    double energy = 0;
    for (int j = 0; j < 3; ++j) {
        double x = simd::get(z.x[j], 0), v = simd::get(z.v[j], 0);
        energy += x*x + v*v;
    }
    return std::sqrt(energy / 3);
}

template<class ContactRule>
void probe(int midi, char label, const Law &law, int command, int rate, ContactRule &solve) {
    const Scale scale = diagnosticScale(midi);
    Key k{};
    Damper damper{};
    k.damperState = &damper;
    k.init(midi, float(rate));
    float velocity = float(command);
    if (command == 0) {
        int v = 1;
        while (v < 126 && k.speeds[v+1] < 2.5f)
            ++v;
        velocity = v + (2.5f - k.speeds[v]) / (k.speeds[v+1] - k.speeds[v]);
    }
    const float launch = k.strike(velocity, 0, 1.f);
    if (label != 'J') {
        k.felt.power = law.power;
        k.felt.hysteresis = law.loss / launch;
        k.stiffnessN = k.felt.mass * law.factor * std::pow(launch, law.exponent);
    }
    if ((command == 0 && std::abs(launch - 2.5f) > 1.e-5f) ||
        k.strings != 3 || k.axial.groups || !damper.raised())
        throw std::runtime_error("unsupported contact");

    // A fully lifted first blow has no foot loss. Compare all motion at
    // the same 12 ms. Keep a separate observation just at the final push.
    const int end = 12 * rate / 1000;
    int bursts = 0, last = 0, first = -1;
    double impulse = 0, lastRadius = 0, peak = 0;
    std::complex<double> fundamental{};
    bool pushing = false;
    for (int i = 0; i < end; ++i) {
        float a = 0, b = 0;
        const float loss = k.extraLoss;
        k.extraLoss = loss < 3.e-8f ? 0.f : loss*k.lossRetention;
        if (k.contact) {
            const float f = solve(k);
            k.step<3, true>(loss, a, b, f);
            if (!std::isfinite(f) || f < 0)
                throw std::runtime_error("invalid pressure");
            if (f > 0) {
                if (first < 0)
                    first = i;
                if (!pushing)
                    ++bursts;
                last = i + 1;
                peak = std::max(peak, double(f));
                impulse += double(f) * k.dt;
                fundamental += std::polar(double(f) * k.dt, -2 * std::numbers::pi * scale.f * i * k.dt);
                lastRadius = radius(k);
            }
            pushing = f > 0;
        } else {
            k.step<3, false>(loss, a, b);
        }
    }
    const double phi = simd::get(k.g[0].impulse, 0) / k.dtInvMass;
    const double motion = radius(k);
    if (!std::isfinite(motion) || !std::isfinite(k.vh) || !std::isfinite(lastRadius))
        throw std::runtime_error("nonfinite state");
    if (std::abs(impulse - (double(launch)-k.vh)*k.felt.mass) > .001*impulse)
        throw std::runtime_error("impulse check");
    std::cout << midi << ',' << label << ',' << closeToCapo << ',' << rate << ',' << command << ','
              << launch << ',' << k.felt.power << ',' << k.stiffnessN << ',' << scale.point << ','
              << peak << ',' << first << ',' << last << ',' << bursts << ',' << k.contact << ','
              << -k.vh << ',' << impulse << ',' << std::abs(fundamental) << ',' << phi << ','
              << lastRadius << ',' << motion << '\n';
}
}
}

void fields() {
    using namespace piano::physics;
    std::cout.exceptions(std::ios::badbit | std::ios::failbit);
    std::cout << std::setprecision(17)
              << "midi,law,short,rate,command,launch,power,K,point,peak,first,last,bursts,remaining,"
                 "rebound,impulse,F1,phi,at_release,at_12ms\n";
}

#ifndef ATELIER_STRIKE_DRIVER
int main(int argc, char **argv) try {
    using namespace piano::physics;
    if (argc != 2)
        throw std::runtime_error("expected calibration file");
    std::ifstream in(argv[1]);
    fields();
    auto solve = [](Key& k){ return k.hammer<3, false>(); };
    for (int key = 81; key <= 108; ++key)
        for (char label : {'J', 'K', 'P', 'L'}) {
            int midi;
            char name;
            Law law;
            if (label != 'J' && (!(in >> midi >> name >> law.power >> law.loss >> law.factor >> law.exponent)
                                 || midi != key || label != name || law.factor <= 0))
                throw std::runtime_error("calibration mismatch");
            for (bool shorter : {false, true}) {
                closeToCapo = shorter;
                for (int rate : {48000, 96000})
                    for (int v = key == 96 ? 0 : 1; v <= 127; ++v)
                        probe(key, label, law, v, rate, solve);
            }
        }
    std::cout.flush();
    return 0;
} catch (const std::exception &e) {
    std::cerr << "R103: " << e.what() << '\n';
    return 1;
}
#endif
