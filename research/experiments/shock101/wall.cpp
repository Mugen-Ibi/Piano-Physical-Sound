// R101. Use the product contact law with immobile support, no string
// compliance, and either actual per-blow stiffness or the bare felt.
#include "parameters/keyboard.h"
#include "parameters/felt.h"
#include "parameters/touch.h"
#include "numerics/contact.h"
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace {
using namespace piano::physics;

void measure(int key, int speed, bool bare, int rate) {
    const auto scale = scaleAt(key);
    const auto felt = hammerDesign(key, scale.t, scale.f);
    const auto table = hammerSpeeds(key);
    const float request = float(speed);
    int i = 1;
    while (i < 126 && table[i + 1] < request)
        ++i;
    if (!(table[i] <= request && table[i + 1] >= request && table[i] < table[i + 1]))
        throw std::runtime_error("unreachable impact speed");
    const float command = float(i) + (request - table[i]) / (table[i + 1] - table[i]);
    const float p = launchPressure(command);
    const float launch = launchSpeed(table, command, 0, p);
    if (std::abs(launch - request) > 2.e-6f)
        throw std::runtime_error("command inverse");
    const auto [brightness, tint] = voicing(key, command, 1, 0, launch, felt.power, felt.periodRatio);
    const float K = bare ? felt.hardness : felt.stiffness(command, launch, brightness, p, 0, key);
    const float dt = 1.f / rate, c = dt * dt / felt.mass;
    float x = 0, v = launch;
    std::cout << key << ',' << speed << ',' << bare << ',' << rate << ',' << command << ',' << launch
              << ',' << felt.mass << ',' << K << ',' << felt.power << ',' << felt.hysteresis;
    for (int t = 0; t < rate / 100; ++t) {
        const float force = solveContact({x + dt * v, x, c, dt, K, felt.power, felt.hysteresis});
        v -= dt * force / felt.mass;
        x += dt * v;
        if (!(force >= 0 && force < 950 && std::isfinite(x) && std::isfinite(v)))
            throw std::runtime_error("invalid or saturated contact");
        std::cout << ',' << force;
        if (x <= 0 && v < 0) {
            std::cout << '\n';
            return;
        }
    }
    throw std::runtime_error("no rebound in 10 ms");
}
}

int main() try {
    std::cout << std::setprecision(10)
              << "midi,speed,bare,rate,velocity,launch_m_s,mass_kg,k_N_per_mm_power,power,hysteresis_s_m,forces_N...\n";
    for (int k : {21, 57, 69, 81, 93, 98, 101})
        for (int v : {1, 2, 4})
            for (bool bare : {false, true})
                for (int rate : {48000, 96000, 384000, 1536000})
                    measure(k, v, bare, rate);
    std::cout.flush();
    return !std::cout;
} catch (const std::exception &e) {
    std::cerr << "R101: " << e.what() << '\n';
    return 1;
}
