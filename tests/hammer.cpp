// String bank only. The independent action can sound before string contact.
#include "strings.h"
#include <Windows.h>
#include <iostream>
#include <stdexcept>

using piano::physics::Strings;

namespace {
struct Chunk {
    float left[64]{}, right[64]{}, bass[64]{}, treble[64]{};
    void read(Strings &s, int frames) {
        float lift[64];
        std::fill_n(lift, frames, 1.f);
        s.block(left, right, frames, lift, bass, treble);
    }
};
void advance(Strings &s, int frames) {
    for (int j = 0; j < frames; j += 64)
        Chunk{}.read(s, std::min(64, frames-j));
}
void checkUpperLoad(int rate, bool wide) {
    auto bank = wide ? piano::physics::makeAVX(rate) : piano::physics::makeSSE(rate);
    for (int k : {78, 80, 89, 93, 96, 103, 108}) {
        bank->reset();
        bank->strike(k - 21, 76, 0, 1);
        double peak = 0;
        for (int block = 0; block < 8; ++block) {
            Chunk{}.read(*bank, 37);
            for (int i = 0; i < 37; ++i) {
                const double load = bank->bridge.upper[i];
                if (!std::isfinite(load) || load < 0 || load > 950. * .05)
                    throw std::runtime_error("invalid treble support force");
                // The projection overlaps the conventional contact path at 80.
                // The ratio is independent of hammer dynamics. The 16 kHz
                // truncation is common to the three sample rates.
                if (k == 80) {
                    // Double precision, fifteen alternating modal terms.
                    double expected = bank->bridge.contact[i] * 0.00031489634;
                    if (std::abs(load - expected) > 2.e-7 + .002 * expected)
                        throw std::runtime_error("treble projection out of range");
                }
                peak = std::max(peak, load);
            }
        }
        if ((k == 78) != (peak == 0))
            throw std::runtime_error("missing or early treble projection");
        bank->reset();
        Chunk{}.read(*bank, 64);
        for (float load : bank->bridge.upper)
            if (load != 0)
                throw std::runtime_error("stale treble load");
    }
}
void checkContactRoot(bool wide) {
    auto make = wide ? piano::physics::makeAVX : piano::physics::makeSSE;
    {
        auto bank = make(44100);
        for (int j = 0; j < 3; ++j) {
            bank->strike(51-21, 127, 0, 1.5f);
            advance(*bank, 3087);
        }
        bank->strike(51-21, 127, 0, 1.5f);
        Chunk{}.read(*bank, 2);
        // Sample 1 of blow four. Project the observed 48% bridge
        // contribution back to N. Independent bisection gave 203.148 N.
        // Bisection away from a converged float used to give 251.977 N.
        const double force = bank->bridge.contact[1] / .48;
        if (!std::isfinite(force) || std::abs(force - 203.148) > 1.)
            throw std::runtime_error("contact force left the root on a hard restrike");
    }
    {
        // Deliberately beyond playable rates to exercise the unilateral cap.
        auto bank = make(96000);
        for (int j = 0; j < 128; ++j) {
            bank->strike(37-21, 127, 0, 1.5f);
            advance(*bank, 32);
        }
        bank->strike(37-21, 127, 0, 1.5f);
        const double projection = 1. - .52 * piano::physics::ease(5.f / 13.f);
        double peak = 0;
        for (int block = 0; block < 2; ++block) {
            Chunk{}.read(*bank, 64);
            for (int i = 0; i < 64; ++i) {
                const double force = bank->bridge.contact[i] / projection;
                if (!std::isfinite(force) || force < 0 || force > 950.001)
                    throw std::runtime_error("non-physical contact force");
                peak = std::max(peak, force);
            }
        }
        if (peak < 949.999)
            throw std::runtime_error("missed contact force saturation");
    }
}
void check(int rate, bool wide, int block, int delay) {
    auto make = wide ? piano::physics::makeAVX : piano::physics::makeSSE;
    auto original = make(rate), repeated = make(rate);
    for (float una : {0.f, 1.f}) {
        for (auto *s : {original.get(), repeated.get()}) {
            s->reset();
            s->strike(0, 127, 0, 1);
            const int gate = rate / 25;
            advance(*s, gate);
            s->dampers[0].held = false;
            advance(*s, delay-gate);
        }
        // At this phase the receding A0 wire initially moves faster than
        // the soft hammer. Its first contact is on the return, after 25 ms.
        repeated->strike(0, 1, una, 1);
        int first = -1;
        double diff = 0, residual = 0, before = 0;
        for (int j = 0; j < rate / 20; j += block) {
            Chunk a, b;
            a.read(*original, block);
            b.read(*repeated, block);
            for (int i = 0; i < block; ++i) {
                const float load = repeated->bridge.contact[i];
                if (!std::isfinite(load) || load < 0 || original->bridge.contact[i] != 0)
                    throw std::runtime_error("invalid bridge force");
                if (load > 0 && first < 0)
                    first = j+i;
                double dl = a.left[i]-b.left[i], dr = a.right[i]-b.right[i];
                if (first < 0) {
                    residual += double(a.left[i])*a.left[i] + double(a.right[i])*a.right[i];
                    before += dl*dl + dr*dr;
                } else {
                    diff += dl*dl + dr*dr;
                }
            }
        }
        std::cout << "{\"rate\":" << rate << ",\"avx\":" << wide << ",\"soft\":" << una
                  << ",\"block\":" << block << ",\"first\":" << first << ",\"pre\":" << before
                  << ",\"post\":" << diff << "}\n";
        if (first <= rate/40 || first >= rate/20 || !(residual > 0 && std::isfinite(residual)))
            throw std::runtime_error("missed, early or inaudible return");
        if (before != 0 || !(diff > 0 && std::isfinite(diff)))
            throw std::runtime_error("restrike must change the string output only on contact");
    }
}
} // namespace

int main() try {
    for (bool wide : {false, true}) {
        if (wide && !IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
            continue;
        checkContactRoot(wide);
        for (int rate : {44100, 48000, 96000})
            checkUpperLoad(rate, wide);
        check(44100, wide, 37, 4831);
        check(48000, wide, 64, 5258);
        check(96000, wide, 29, 10516);
    }
} catch (const std::exception &ex) {
    std::cerr << ex.what() << '\n';
    return 1;
}
