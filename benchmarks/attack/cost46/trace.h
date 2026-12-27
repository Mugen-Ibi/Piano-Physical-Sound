#pragma once
#include <cstdlib>

namespace piano::physics {
struct Sample {
    int midi, remaining, groups, shifted, tracked;
    float push, compression, position, velocity;
};
static_assert(sizeof(Sample) == 36);
struct Trace {
    Sample row[88 * 64];
    int used{};
    void append(Sample s) {
        if (used == 88 * 64) std::abort();
        row[used++] = s;
    }
};
extern Trace trace46[2];
} // namespace piano::physics
