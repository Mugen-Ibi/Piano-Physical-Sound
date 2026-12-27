// R45g. Rigid target, no string displacement or added mass.
#include "numerics/contact.h"
#include "parameters/felt.h"
#include "parameters/keyboard.h"
#include "parameters/touch.h"
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>

using namespace piano::physics;

static float command(int midi, float velocity) {
    auto speeds = hammerSpeeds(midi);
    for (int j = 2; j <= 127; ++j)
        if (speeds[j] <= speeds[j-1])
            throw std::runtime_error("non-monotone table");
    auto hi = std::lower_bound(speeds.begin()+1, speeds.end(), velocity);
    if (hi == speeds.end() || hi == speeds.begin()+1)
        throw std::runtime_error("velocity outside range");
    const int i = int(hi - speeds.begin()) - 1;
    const float midiVelocity = float(i) + (velocity - speeds[i]) / (speeds[i+1] - speeds[i]);
    const float back = launchSpeed(speeds, midiVelocity, 0.f, launchPressure(midiVelocity));
    if (std::abs(velocity - back) > .00001f)
        throw std::runtime_error("command error");
    return midiVelocity;
}

static void pulse(std::ostream &out, int midi, int velocity, int rate, bool bare) {
    const auto k = scaleAt(midi);
    const auto felt = hammerDesign(midi, k.t, k.f);
    const float v0 = float(velocity), u = command(midi, v0);
    const float stiffnessN = bare ? felt.hardness : felt.stiffness(u, v0, 1.f, launchPressure(u), 0.f, midi);
    const float dt = 1.f / float(rate), compliance = dt * dt / felt.mass;
    float x = 0, v = v0;
    out << midi << ' ' << velocity << ' ' << rate << ' ' << int(bare) << ' ' << u << ' '
        << k.f << ' ' << felt.mass << ' ' << felt.power << ' ' << felt.hysteresis << ' '
        << felt.hardness << ' ' << stiffnessN;
    for (int i = 0; i < rate/20; ++i) {
        const float force = solveContact({x + dt * v, x, compliance, dt, stiffnessN,
                                          felt.power, felt.hysteresis});
        v -= dt * force / felt.mass;
        x += dt * v;
        if (!std::isfinite(x) || !std::isfinite(v) || !(force >= 0 && force <= 950))
            throw std::runtime_error("unstable reaction");
        out << ' ' << force;
        if (force == 0 && x < 0 && v < 0) {
            out << ' ' << v << '\n';
            return;
        }
    }
    throw std::runtime_error("escape limit");
}

int main(int argc, char **argv) {
    if (argc != 2)
        return 1;
    std::ofstream file;
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file.open(argv[1], std::ios::out | std::ios::binary);
    file << std::setprecision(std::numeric_limits<float>::max_digits10);
    int count;
    if (!(std::cin >> count))
        return 2;
    for (int i = 0; i < count; ++i) {
        int k, v, r, b;
        if (!(std::cin >> k >> v >> r >> b) || k < 21 || k > 108 || v < 1 || v > 5 ||
            r < 44100 || r > 96000 || (b != 0 && b != 1))
            return 3;
        pulse(file, k, v, r, b != 0);
    }
    file.close();
}
