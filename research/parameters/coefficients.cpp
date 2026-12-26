// Export the current instrument on its native grids. No duplicated
// coefficient curves, simulation, input data, or Python linkage.
#include "parameters/coupling.h"
#include "parameters/felt.h"
#include "parameters/projection.h"
#include "parameters/touch.h"
#include "physics/termination.h"
#include <iomanip>
#include <iostream>
#include <limits>
#include <string_view>

namespace {
using namespace piano::physics;

template <class First, class... T> void columns(First first, T... rest) {
    std::cout << first;
    ((std::cout << ',' << rest), ...);
}

template <class... T> void row(T... fields) {
    columns(fields...);
    std::cout << '\n';
}

void showScale() {
    row("key", "strings", "f", "b", "length", "tension", "modalMass", "point", "mass", "hardness", "power",
        "hysteresis", "periodRatio", "detune", "normal", "pooled", "trim", "pan", "contactGain", "damperLoss48",
        "damperStep48", "undamped");
    for (int k = 21; k <= 108; ++k) {
        const auto s = scaleAt(k);
        const auto h = hammerDesign(k, s.t, s.f);
        const Regulation r(k);
        row(k, s.strings, s.f, s.b, s.length, s.tension, s.modalMass(), s.point, h.mass, h.hardness, h.power,
            h.hysteresis, h.periodRatio, r.detune, r.normal, r.pooled, r.trim, r.panPosition(s.t), r.contactGain(),
            damperLoss(k, 1.f / 48000), damperStep(k, 1.f / 48000), int(k >= firstUndamped));
    }
}

void showModes() {
    row("key", "n", "fn", "beta", "wire", "bridge", "lateral", "transfer", "split", "fraction",
        "separation", "pickup", "bridgeRatio", "side", "footprint", "wire1", "wire2", "wire3");
    for (int k = 21; k <= 108; ++k) {
        const auto s = scaleAt(k);
        const Regulation r(k);
        for (int n = 1; n <= 96; ++n) {
            const float fn = partial(s.f, s.b, n);
            if (fn > 16000)
                break;
            const auto p = partition(r, n, fn);
            const auto loss = lossRates(r, s, p, n, fn);
            const auto pair = lateralPair(r, n, fn);
            const auto v = projectPressure(s, r, n, fn, p.beta, loss.transfer);
            columns(k, n, fn, p.beta, loss.wire, loss.bridge, loss.lateral, loss.transfer, pair.split,
                    pair.fraction, pair.separation, v.pickup, v.bridgeRatio, v.side, feltFootprint(s.t, fn, n));
            // Fill only the wires that exist. A blank and a zero have different meanings.
            for (int j = 0; j < 3; ++j) {
                std::cout << ',';
                if (j < s.strings)
                    std::cout << r.offsetCents(j, n, fn, s.b, s.strings);
            }
            std::cout << '\n';
        }
    }
}

void showTouch() {
    row("key", "velocity", "soft", "brightness", "speed", "pressure", "effectiveBrightness", "tint", "stiffnessN");
    for (int k = 21; k <= 108; ++k) {
        const auto s = scaleAt(k);
        const auto h = hammerDesign(k, s.t, s.f);
        const auto table = hammerSpeeds(k);
        for (int v = 1; v <= 127; ++v) {
            const float pressure = launchPressure(float(v));
            for (float soft : {0.f, .5f, 1.f}) {
                const float speed = launchSpeed(table, float(v), soft, pressure);
                for (float brightness : {.5f, 1.f, 1.5f}) {
                    const auto c = voicing(k, float(v), brightness, soft, speed, h.power, h.periodRatio);
                    row(k, v, soft, brightness, speed, pressure, c.brightness, c.tint,
                        h.stiffness(float(v), speed, c.brightness, pressure, soft, k));
                }
            }
        }
    }
}
} // namespace

int main(int argc, char **argv) {
    std::ios::sync_with_stdio(false);
    std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
    const std::string_view grid = argc == 2 ? argv[1] : "";
    if (grid == "scale")
        showScale();
    else if (grid == "modes")
        showModes();
    else if (grid == "touch")
        showTouch();
    else {
        std::cerr << "Usage: coefficients scale|modes|touch\n";
        return 2;
    }
    std::cout.flush();
    return std::cout ? 0 : 1;
}
