#include "piano.h"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <vector>

// The signal must retain a clear mono component and a nontrivial stereo
// component across the keyboard. Measure 20-200 ms, excluding room tails.
int main() {
    bool ok = true;
    for (int fs : {44100, 48000, 96000}) {
        piano::Piano p(fs);
        std::vector<float> audio(2 * (fs/5));
        for (int velocity : {32, 76, 116}) {
            double bass = 0, treble = 0, maxBalance = 0, minSide = 0, minMid = 0, sumSide = 0;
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
                maxBalance = std::max(maxBalance, std::abs(balance));
                if (side < minSide) { minSide = side; quietest = key; }
                if (mid < minMid) { minMid = mid; weakest = key; }
                sumSide += side;
            }
            std::cout << "{\"rate\":" << fs << ",\"velocity\":" << velocity
                      << ",\"bass_R_over_L_db\":" << bass << ",\"treble_R_over_L_db\":" << treble
                      << ",\"max_balance_db\":" << maxBalance << ",\"mean_side_db\":" << sumSide/88
                      << ",\"min_side_db\":" << minSide << ",\"min_side_key\":" << quietest
                      << ",\"min_mono_db\":" << minMid << ",\"min_mono_key\":" << weakest << "}\n";
            if (minSide < -30 || minMid < -12 || maxBalance > 20 || treble < .5 || bass > -.5 || treble < bass + 2)
                ok = false;
        }
    }
    return ok ? 0 : 1;
}
