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
        double worst = -200, maxStep = 0;
        for (int key = 0; key < 88; ++key) {
            for (auto *bank : {narrow.get(), wide.get()}) {
                bank->reset();
                bank->strike(key, 38, .2f, 1);
            }
            double residual = 0, power = 0;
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
                for (int i = 0; i < 256; ++i) {
                    const double d = double(a[i]) - b[i];
                    power += double(a[i]) * a[i];
                    residual += d * d;
                    maxStep = std::max(maxStep, std::abs(d));
                }
            }
            if (!(power > 0 && std::isfinite(residual) && std::isfinite(power)))
                return 1;
            worst = std::max(worst, 10 * std::log10(residual / power + 1.e-20));
        }
        std::cout << "{\"rate\":" << rate << ",\"worst_difference_db\":" << worst
                  << ",\"max_abs\":" << maxStep << "}\n";
        if (worst > -65)
            return 1;
    }
}
