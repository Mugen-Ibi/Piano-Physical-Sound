#include "physics/strings.h"
#include "platform/cpu.h"
#include <array>
#include <cmath>
#include <iostream>

// Compare a group of live hammers against isolated keys on the same
// backend. An isolated hammer must take the scalar contact solver. Local
// bridge loads are independent before dispersion and sympathetic coupling.
static bool checkChords(int rate) {
    using namespace piano::physics;
    auto together = makeAVX(rate);
    std::array<std::unique_ptr<Strings>, 4> single;
    for (auto& bank : single)
        bank = makeAVX(rate);
    constexpr int chords[][4]{{21, 22, 25, 28}, {29, 33, 34, 40}, {41, 48, 52, 58},
                               {68, 69, 70, 71}, {54, 66, 83, 97}, {89, 95, 101, 108}};
    constexpr int sizes[]{1, 7, 31, 64, 63};
    constexpr float strength[]{1, 77.5f, 127, 43};
    constexpr float shifts[]{1, .22f, .73f, .5f};
    for (auto& chord : chords) {
        together->reset();
        for (auto& bank : single)
            bank->reset();
        for (int b = 0; b < 64; ++b) {
            int n = sizes[b % 5];
            float lift[64];
            std::fill_n(lift, n, b < 20 ? 1.f : .52f);
            auto render = [&](Strings& bank) {
                float out[256]{};
                bank.block(out, out + 64, n, lift, out + 128, out + 192);
            };
            for (int i = 0; i < 4; ++i) {
                const int key = chord[i] - 21;
                for (auto* bank : {together.get(), single[i].get()}) {
                    if (b == 0 || b == 13 || b == 28 + i || b == 45 || b == 52) {
                        const float soft = b == 13 ? .6f : b == 52 ? shifts[i] : 0.f;
                        bank->strike(key, strength[(b + i) % 4], soft, 1);
                    }
                    if (b == 23)
                        bank->dampers[key].held = false;
                }
            }
            render(*together);
            BridgeField::Buffer contact{}, upper{}, common{}, contrast{};
            for (int i = 0; i < 4; ++i) {
                render(*single[i]);
                const int key = chord[i] - 21;
                const auto& solo = single[i]->bridge;
                for (int t = 0; t < n; ++t) {
                    if (together->bridge.local[key][t] != solo.local[key][t])
                        return false;
                    contact[t] += solo.contact[t];
                    upper[t] += solo.upper[t];
                    common[t] += solo.common[t];
                    contrast[t] += solo.contrast[t];
                }
            }
            const auto& all = together->bridge;
            for (int t = 0; t < n; ++t)
                if (all.contact[t] != contact[t] || all.upper[t] != upper[t] ||
                    all.common[t] != common[t] || all.contrast[t] != contrast[t])
                    return false;
        }
    }
    return true;
}

// Exercise both real code paths in one process, including overlapping
// hammer contacts and half-damped re-strikes. Compare the signal before
// soundboard, room, noise and output protection can mask deviations.
int main() {
    if (!piano::platform::avx2())
        return 77;
    for (int rate : {44100, 48000, 88200, 96000}) {
        if (!checkChords(rate)) {
            std::cerr << "chord and individual bridge loads differ at " << rate << " Hz\n";
            return 1;
        }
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
