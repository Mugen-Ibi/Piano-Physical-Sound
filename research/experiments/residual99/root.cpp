// Recreate the hard fourth strike in tests/hammer.cpp. Check the actual
// new scalar equation with a separate double precision bisection.
#include "physics/strings.cpp"
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace piano::physics {
void checkRoot(bool residual) {
    Key key{};
    Damper damper{};
    key.damperState = &damper;
    key.init(51, 44100);
    if (!residual) key.tailNormal = key.tailLateral = 0;
    auto block = [&](int n) {
        BridgeField field{};
        BridgeField::Buffer l{}, r{}, lift{}, bass{}, treble{};
        lift.fill(1.f);
        field.reset(n);
        key.run<3>(l.data(), r.data(), n, lift.data(), bass.data(), treble.data(), field);
        return field.contact[0] / key.contactGain;
    };
    for (int j = 0; j < 3; ++j) {
        key.strike(127, 0, 1.5f);
        for (int n = 3087; n > 0; n -= 64) block(std::min(n, 64));
    }
    key.strike(127, 0, 1.5f);
    const auto first = block(1);
    const double free = key.predict<3, false>(), old = key.compression;
    double lo = 0, hi = 950;
    for (int i = 0; i < 70; ++i) {
        const double f = .5 * (lo + hi), end = free - key.compliance * f;
        const double mm = 500 * (old + end);
        const double damp = std::clamp(1. + key.felt.hysteresis * (end - old) / key.dt, .18, 1.9);
        const double load = key.stiffnessN * std::pow(std::max(0., mm), key.felt.power) * damp;
        if (load > f)
            lo = f;
        else
            hi = f;
    }
    const double second = block(1);
    std::cout << std::setprecision(10) << (residual ? "B" : "J") << " first=" << first
              << " tail_um_per_N=" << 1.e6 * key.tailCompliance << " old_um=" << 1.e6 * old
              << " free_um=" << 1.e6 * free << " second=" << second << " bisection=" << hi << '\n';
    if (!(std::abs(second - hi) < .01))
        throw std::runtime_error("bad root");
}
}

int main() try {
    piano::physics::checkRoot(false);
    piano::physics::checkRoot(true);
    return 0;
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
