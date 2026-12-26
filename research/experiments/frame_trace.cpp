// R33c diagnostic. Observe existing states after the real Action update. Only
// the grouping of the pressure sum is changed, never a model recurrence.
#include "physics/action.h"
#include "acoustics/field.h"
#include "parameters/touch.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <memory>
#include <stdexcept>

namespace {
using namespace piano;
using namespace piano::physics;
constexpr int rate = 48000, lead = rate / 10, frames = rate / 2;
constexpr float dt = 1.f / rate;

void check(bool ok, const char *message) {
    if (!ok)
        throw std::runtime_error(message);
}

struct Return {
    int at = -1;
    float impact = 0, kick = 0;
};

Return release(Action &a, int key, float speed, float support, bool catchKey) {
    a.reset();
    a.strike(key, speed);
    a.release(key, support);
    Return r;
    r.kick = a.returnKick;
    for (int i = 0; i < 2 * a.bed.travel; ++i) {
        if (catchKey && i == a.bed.travel - 1)
            a.strike(key, speed);
        Keybed::Mask mask{};
        a.bed.collect(&mask, 1);
        a.next(0, mask, 0);
        if (mask) {
            check(key >= Keybed::start && mask == (Keybed::Mask(1) << (key - Keybed::start)),
                  "unexpected key return");
            check(r.at == -1 && a.bed.rebound > 0, "invalid or repeated return");
            r.at = i;
            r.impact = a.bed.rebound;
        }
    }
    check(!a.bed.returning && r.at == (key >= 71 && !catchKey ? 1728 : -1), "unexpected arrival");
    return r;
}

void project(acoustics::Field &field, float mid, float side, float *output) {
    const Params defaults{};
    const auto z = field.project({}, {0, 0, mid, side}, defaults);
    field.write(output, z, defaults);
}

void run(std::ofstream &stream) {
    auto frame = std::make_unique<acoustics::Field>(rate, dt);
    auto bed = std::make_unique<acoustics::Field>(rate, dt);
    Action action(rate, dt);
    std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
    std::cout << "key,velocity,speed,landing,rebound,kick0,kick1,bed";
    for (int j = 0; j < 32; ++j)
        std::cout << ",x" << j;
    std::cout << ",case_error\n";
    for (int k : {43, 44, 54, 60, 69, 70, 71, 80, 83, 84}) {
        for (int v : {32, 76, 116}) {
            float speed = launchSpeed(hammerSpeeds(k), float(v), 0, launchPressure(float(v)));
            const auto dry = release(action, k, speed, 0, false);
            const auto wet = release(action, k, speed, 1, false);
            check(dry.impact == wet.impact && dry.kick > wet.kick, "pedal support mismatch");
            for (float support : {0.f, 1.f})
                release(action, k, speed, support, true);

            action.reset();
            frame->reset({});
            bed->reset({});
            float error = 0;
            // Isolate held-key excitation. No descending dampers or release
            // contacts. The separate remainder run includes all other paths.
            for (int i = 0; i < frames; ++i) {
                if (i == lead) {
                    action.strike(k, speed);
                    std::cout << k << ',' << v << ',' << speed << ',' << dry.at << ',' << dry.impact
                              << ',' << dry.kick << ',' << wet.kick << ',' << simd::get(action.bed.ring.x, 0);
                    for (const auto &m : action.frame)
                        for (int j = 0; j < 4; ++j)
                            std::cout << ',' << simd::get(m.x, j);
                }
                const auto whole = action.next(0, 0, i % BridgeField::frames);
                const auto read = [](const Frame &p) { return _mm_mul_ps(p.v, p.level); };
                const auto box = _mm_sub_ps(read(action.bed.ring), read(action.bed.rise));
                const float bm = dsp::sum4(box);
                const float bs = dsp::sum4(_mm_mul_ps(box, action.bed.ring.side));
                auto mid = _mm_setzero_ps(), side = _mm_setzero_ps();
                for (const auto &p : action.frame) {
                    const auto band = read(p);
                    mid = _mm_add_ps(mid, band);
                    side = _mm_add_ps(side, _mm_mul_ps(band, p.side));
                }
                const float fm = dsp::sum4(mid), fs = dsp::sum4(side);
                error = std::max({error, std::abs((bm + fm) - whole.caseMid),
                                  std::abs((bs + fs) - whole.caseSide)});
                std::array<float, 4> sample;
                project(*frame, fm, fs, sample.data());
                project(*bed, bm, bs, sample.data() + 2);
                stream.write(reinterpret_cast<const char *>(sample.data()), 4 * sizeof(float));
            }
            std::cout << ',' << error << '\n';
        }
    }
}
} // namespace

int main(int argc, char **argv) {
    if (argc != 2)
        return 2;
    try {
        _mm_setcsr(_mm_getcsr() | 0x8040u);
        std::ofstream file(argv[1], std::ios::binary);
        file.exceptions(std::ios_base::failbit | std::ios_base::badbit);
        run(file);
        file.close();
        return std::cout.good() ? 0 : 1;
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
