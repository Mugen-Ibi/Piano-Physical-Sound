#include "atelier/piano.h"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

namespace {
struct Result {
    double initial, first, late;
};

double level(const std::vector<float> &x, int start, int end) {
    double power = 0;
    for (int i = 2 * start; i < 2 * end; ++i) {
        power += double(x[i]) * x[i];
    }
    if (!std::isfinite(power))
        throw std::runtime_error("nonfinite power");
    return 10 * std::log10(power / (2 * (end - start)) + 1e-24);
}

// Corresponds to the selective damping measurement in Lehtonen et al.
// (JASA 2007, p. 1793). Stop only the struck course and its local modes.
Result measure(piano::Piano &p, int fs, int key, int velocity, float resonance) {
    p.setParams({.25f, 1, resonance, 0});
    p.reset();
    p.control(64, 127);
    std::vector<float> x(7 * fs);
    p.render(x.data(), fs / 2);
    p.noteOn(key, velocity);
    p.render(x.data(), 2 * fs);
    p.stopCourse(key);
    p.render(x.data() + 4 * fs, 3 * fs / 2);
    double initial = level(x, fs / 5, 7 * fs / 10);
    return {initial, level(x, 22 * fs / 10, 27 * fs / 10) - initial, level(x, 3 * fs, 7 * fs / 2) - initial};
}
} // namespace

int main() try {
    constexpr int fs = 48000;
    piano::Piano p(fs);
    double low = 0, high = 0;
    for (int k : {21, 24, 28, 33, 36, 40, 45, 48, 55, 60, 64, 69, 74, 79, 84, 88, 93, 96, 103, 108}) {
        auto r = measure(p, fs, k, 76, 1);
        if (k <= 36)
            low += r.late / 5;
        if (k >= 93)
            high += r.late / 4;
        std::cout << std::setprecision(7) << "{\"key\":" << k << ",\"initial_dbfs\":" << r.initial
                  << ",\"first_db\":" << r.first << ",\"late_db\":" << r.late << "}\n";
        if (r.initial < -100 || r.late > -20 || r.late < -65)
            throw std::runtime_error("selective decay out of range");
    }
    // Register averages, not per-note predictions for a particular piano.
    if (std::abs(low + 30) > 5 || std::abs(high + 45) > 5)
        throw std::runtime_error("sympathetic balance");
    for (int rate : {44100, 48000, 96000}) {
        piano::Piano q(rate);
        auto off = measure(q, rate, 36, 76, 0);
        auto on = measure(q, rate, 36, 76, 1);
        if (off.late > -95 || on.late < -38 || on.late > -21 || std::abs(on.initial - off.initial) > 2)
            throw std::runtime_error("sympathetic isolation");
    }
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
