#include "atelier/piano.h"
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <vector>

// A captured C2 is a receiver. Subtract four matched renders to remove
// its own attack and the source signal, then measure after the source stops.
namespace {
using Signal = std::vector<float>;
Signal take(piano::Piano &p, int n) {
    Signal a(n * 2);
    p.render(a.data(), n);
    return a;
}
Signal receiver(piano::Piano &p, int rate, int source, bool capture, bool play) {
    p.reset();
    p.noteOn(36, 1);
    take(p, rate / 8);
    p.control(66, capture ? 127 : 0);
    p.noteOff(36);
    take(p, rate / 2);
    if (play)
        p.noteOn(source, 85);
    take(p, rate / 5);
    if (play)
        p.noteOff(source);
    take(p, rate / 2);
    return take(p, rate / 4);
}
double induced(piano::Piano &p, int rate, int source) {
    auto both = receiver(p, rate, source, true, true);
    auto exciter = receiver(p, rate, source, false, true);
    auto quiet = receiver(p, rate, source, true, false);
    auto base = receiver(p, rate, source, false, false);
    double energy = 0;
    for (size_t i = 0; i < both.size(); ++i) {
        double x = (both[i] - exciter[i]) - (quiet[i] - base[i]);
        energy += x * x;
    }
    return 10 * std::log10(energy / both.size() + 1.e-20);
}
} // namespace
int main() {
    for (int rate : {44100, 48000, 96000}) {
        piano::Piano p(rate);
        p.setParams({.5f, 1, 1, 0});
        double near = induced(p, rate, 64);
        double far = induced(p, rate, 65);
        p.setParams({.5f, 1, 0, 0});
        double disabled = induced(p, rate, 64);
        std::cout << std::setprecision(8) << "{\"rate\":" << rate << ",\"fifth_partial_dbfs\":" << near
                  << ",\"semitone_up_dbfs\":" << far << ",\"disabled_dbfs\":" << disabled << "}\n";
        if (!(std::isfinite(near) && near > -115 && near > far + 6 && near > disabled + 30))
            return 1;
    }
}
