#include <atelier/piano.h>
#include <array>
#include <cmath>
int main() {
    piano::Piano instrument(48000);
    instrument.control(64, 127);
    instrument.noteOn(69, 91);
    std::array<float, 1024> output{};
    instrument.render(output.data(), 512);
    double energy = 0;
    for (const auto v : output)
        energy += v * v;
    return !(energy > 1e-8 && std::isfinite(energy));
}
