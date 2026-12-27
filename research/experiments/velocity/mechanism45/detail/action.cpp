// Replay only the recorded launch speeds from held, isolated, no-pedal keys.
#include "acoustics/field.h"
#include "physics/action.h"
#include <fstream>
#include <iostream>
#include <vector>

using namespace piano;
using namespace piano::physics;
using namespace piano::acoustics;
constexpr int rate = 48000, frames = 11520;
constexpr float dt = 1.f / rate;

enum Branch { Rail, Noise, FrameOnly, Bed, Short, Slow, Under, Count };
int main() {
    _mm_setcsr(_mm_getcsr() | 0x8040u);
    Action action(rate, dt);
    Field field(rate, dt);
    std::vector<StereoPressure> out(frames);
    std::ofstream file;
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file.open("detail.bin", std::ios::binary);
    int key;
    float speed;
    while (std::cin >> key >> speed) {
        for (int branch = 0; branch < Count; ++branch) {
            field.reset({});
            action.reset();
            action.strike(key, speed);
            if (branch == Rail)
                action.noise = action.knock = 0;
            if (branch == Noise)
                for (auto &p : action.actionModes)
                    p.v = _mm_setzero_ps();
            if (branch == FrameOnly)
                action.bed.reset();
            if (branch == Bed)
                for (auto &p : action.frame)
                    p.x = _mm_setzero_ps();
            if (branch >= Short) {
                for (int g = 0; g < 4; ++g) {
                    if (branch == (g < 2 ? Short : g == 2 ? Slow : Under))
                        continue;
                    auto &p = action.impact[g];
                    p.ring.x = p.ring.v = p.rise.x = p.rise.v = _mm_setzero_ps();
                }
            }
            for (int i = 0; i < frames; ++i) {
                auto &z = out[i];
                if (branch >= Short) {
                    z = {};
                    action.addNearField(z.left, z.right);
                } else {
                    // No release or pedal. Damper return energies stay zero.
                    const auto p = action.next(0, 0, i % BridgeField::frames);
                    const CaseField a{p.pressure, p.railSide, 0, 0}, b{0, 0, p.caseMid, p.caseSide};
                    z = field.project({}, branch <= Noise ? a : b, {});
                }
            }
            file.write(reinterpret_cast<const char *>(out.data()), out.size() * sizeof(StereoPressure));
        }
    }
    file.close();
}
