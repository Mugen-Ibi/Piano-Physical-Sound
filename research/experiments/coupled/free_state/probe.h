#pragma once
#include <memory>

// Compare only typed elements, never struct padding or inactive storage.
struct State {
    int control[12];   // count in lanes, strings, contact, life, precise, ...
    double hammer[9];
    float scalar[40];
    float delay[32];
    double xy[96 * 8];
    float mirror[96 * 8];
    float color[96 * 8];
    int pairs;
    bool packed;       // ownership evidence, not a shared physical coordinate
};
struct Sample { float value[9]; };

enum class Event { reset, strike, shift, latch, release, stop, zeroBoundary };
struct Probe {
    virtual ~Probe() = default;
    virtual float event(int key, Event op) = 0;
    virtual void block(int key, int n, const float *pedal, Sample *dst) = 0;
    virtual void read(int key, State &s) const = 0;
};
using Factory = std::unique_ptr<Probe>(int);
Factory D1, D3, L1, V1, V3;
