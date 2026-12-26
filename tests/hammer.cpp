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
        check(44100, wide, 37, 4831);
        check(48000, wide, 64, 5258);
        check(96000, wide, 29, 10516);
    }
} catch (const std::exception &ex) {
    std::cerr << ex.what() << '\n';
    return 1;
}
