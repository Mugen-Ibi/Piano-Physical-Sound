#include "atelier/piano.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <string_view>
#include <vector>

// The signal must retain a clear mono component and a nontrivial stereo
// component across the keyboard. Measure 20-200 ms, including early reflections.
int main(int argc, char **argv) {
    const bool hall = argc == 2 && std::string_view(argv[1]) == "--hall";
    if (argc != 1 && !hall)
        return 2;
    bool ok = true;
    std::array<std::array<double, 88>, 3> reference{};
    for (int fs : {48000, 44100, 96000}) {
        piano::Piano p(fs);
        if (hall)
            p.setParams({1, 1, 1, 2});
        std::vector<float> audio(2 * (fs/5));
        int row = 0;
        for (int velocity : {32, 76, 116}) {
            double bass = 0, treble = 0, maxBalance = 0, minSide = 0, minMid = 0, sumSide = 0;
            double last = 0, jump = 0, drift = 0, maxDrift = 0;
            int quietest = 0, weakest = 0;
            for (int key = 21; key <= 108; ++key) {
                p.reset();
                p.noteOn(key, velocity);
                p.render(audio.data(), fs/5);
                double l = 0, r = 0, cross = 0;
                for (int j = fs/50; j < fs/5; ++j) {
                    double a = audio[2*j], b = audio[2*j+1];
                    l += a*a;
                    r += b*b;
                    cross += a*b;
                }
                double balance = 10*std::log10(r/l);
                double side = 10*std::log10(.5-cross/(l+r));
                double mid = 10*std::log10(.5+cross/(l+r));
                if (!(std::isfinite(balance) && std::isfinite(side) && std::isfinite(mid)))
                    return 1;
                if (key < 45) bass += balance / 24;
                if (key > 84) treble += balance / 24;
                if (key > 21)
                    jump = std::max(jump, std::abs(balance - last));
                last = balance;
                if (fs == 48000)
                    reference[row][key - 21] = balance;
                const double delta = std::abs(balance - reference[row][key - 21]);
                drift += delta;
                maxDrift = std::max(maxDrift, delta);
                maxBalance = std::max(maxBalance, std::abs(balance));
                if (side < minSide) { minSide = side; quietest = key; }
                if (mid < minMid) { minMid = mid; weakest = key; }
                sumSide += side;
            }
            std::cout << "{\"rate\":" << fs << ",\"velocity\":" << velocity
                      << ",\"bass_R_over_L_db\":" << bass << ",\"treble_R_over_L_db\":" << treble
                      << ",\"mean_drift_db\":" << drift/88 << ",\"max_drift_db\":" << maxDrift
                      << ",\"max_jump_db\":" << jump
                      << ",\"max_balance_db\":" << maxBalance << ",\"mean_side_db\":" << sumSide/88
                      << ",\"min_side_db\":" << minSide << ",\"min_side_key\":" << quietest
                      << ",\"min_mono_db\":" << minMid << ",\"min_mono_key\":" << weakest << "}\n";
            // A device-rate change must not move a note to another apparent
            // position. Keep adjacent-key discontinuities bounded as well.
            if (minSide < -24 || minMid < -9 || maxBalance > 10.5 || treble < .5 || bass > -.5 ||
                treble < bass + 2 || jump > 11.5 || drift / 88 > .12 || maxDrift > 1.)
                ok = false;
            ++row;
        }
    }
    return ok ? 0 : 1;
}
