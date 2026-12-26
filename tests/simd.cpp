#include "strings.h"
#include <Windows.h>
#include <iostream>

// Exercise both real code paths in one process, including overlapping
// hammer contacts and half-damped re-strikes. Compare the signal before
// soundboard, room, noise and output protection can mask deviations.
int main() {
    if (!IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        return 77;
    for (int rate : {44100, 48000, 96000}) {
        auto narrow = piano::physics::makeSSE(rate);
        auto wide = piano::physics::makeAVX(rate);
        double worst = -200, maxStep = 0, worstDrive = -200;
        for (int key = 0; key < 88; ++key) {
            for (auto *bank : {narrow.get(), wide.get()}) {
                bank->reset();
                bank->strike(key, 38, .2f, 1);
            }
            double residual = 0, power = 0;
            double driveError[3]{}, drivePower[3]{};
            for (int j = 0; j < rate / 2; j += 64) {
                if (j == 2048 || j == 7168)
                    for (auto *bank : {narrow.get(), wide.get()})
                        bank->strike(key, j == 2048 ? 124.25f : 79.6f, 0, 1.12f);
                if (j == 4096)
                    narrow->dampers[key].held = wide->dampers[key].held = false;
                float a[256]{}, b[256]{};
                float lift[64];
                for (int i = 0; i < 64; ++i)
                    lift[i] = .45f + .20f * std::sin((i + j) * .001f);
                narrow->block(a, a + 64, 64, lift, a + 128, a + 192);
                wide->block(b, b + 64, 64, lift, b + 128, b + 192);
                const auto &x = narrow->bridge;
                const auto &y = wide->bridge;
                // Only one struck course. Its contribution must cancel
                // exactly when excluded from the common drive.
                if (x.common != x.local[key] || y.common != y.local[key])
                    return 1;
                // A small discrepancy in this feedback path can turn
                // into a different sequence of contacts on a restrike.
                if (x.contact != y.contact) {
                    std::cerr << "contact projection mismatch, MIDI " << key + 21
                              << ", rate " << rate << ", frame " << j << '\n';
                    return 1;
                }
                const float *u[] = {x.common.data(), x.contrast.data(), x.contact.data()};
                const float *v[] = {y.common.data(), y.contrast.data(), y.contact.data()};
                for (int k = 0; k < 3; ++k)
                    for (int i = 0; i < 64; ++i) {
                        double d = double(u[k][i]) - v[k][i];
                        drivePower[k] += double(u[k][i]) * u[k][i];
                        driveError[k] += d * d;
                    }
                for (int i = 0; i < 256; ++i) {
                    const double d = double(a[i]) - b[i];
                    power += double(a[i]) * a[i];
                    residual += d * d;
                    maxStep = std::max(maxStep, std::abs(d));
                }
            }
            if (!(power > 0 && std::isfinite(residual) && std::isfinite(power)))
                return 1;
            for (int k = 0; k < 3; ++k) {
                if (!std::isfinite(drivePower[k]) || !std::isfinite(driveError[k]))
                    return 1;
                if (drivePower[k] == 0) {
                    // The centre of the bridge transition has zero contrast.
                    // Short treble strings have no broadband contact term.
                    if (driveError[k] != 0 || k == 0 || (k == 1 && key != 22) || (k == 2 && key < 62))
                        return 1;
                    continue;
                }
                worstDrive = std::max(worstDrive, 10 * std::log10(driveError[k] / drivePower[k] + 1.e-20));
            }
            worst = std::max(worst, 10 * std::log10(residual / power + 1.e-20));
        }
        std::cout << "{\"rate\":" << rate << ",\"worst_difference_db\":" << worst
                  << ",\"worst_bridge_db\":" << worstDrive
                  << ",\"max_abs\":" << maxStep << "}\n";
        if (worst > -65 || worstDrive > -65)
            return 1;
    }
}
