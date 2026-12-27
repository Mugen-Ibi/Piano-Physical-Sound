#include "base.h"
#include "api.h"
#include <cstdio>
#include <cstdlib>
#include <immintrin.h>
#include <random>
#include <vector>

namespace {
using Inputs = std::vector<Contact>;
constexpr Bits normal = 0x1f80;
constexpr Bits cap = std::bit_cast<Bits>(950.f);
constexpr Bits bits(float f) { return std::bit_cast<Bits>(f); }
constexpr float real(Bits b) { return std::bit_cast<float>(b); }

Inputs original() {
    Inputs inputs;
    inputs.reserve(1000000);
    auto compare = [&](Contact x) { inputs.push_back(x); return true; };
#include "original.inc"
    return inputs;
}

// Sweep the representable neighbours of each target before changing MXCSR.
template<class Emit>
void around(float center, Emit emit) {
    float up = center, down = center;
    emit(center);
    for (int i = 0; i < 16; ++i) {
        emit(up = std::nextafter(up, INFINITY));
        emit(down = std::nextafter(down, -INFINITY));
    }
}

Inputs boundaries() {
    Inputs inputs;
    for (float dt : {1.f/44100, 1.f/48000, 1.f/88200, 1.f/96000, 0x1p-16f}) {
        for (float c : {0x1p-26f, 0x1p-20f, 0x1p-14f}) {
            for (float p : {1.24f, 2.35f, 3.05f}) {
                for (float h : {.03f, .0625f, .12f}) {
                    auto add = [&](float free, float initial, float k = 500.f) {
                        inputs.push_back({free, initial, c, dt, k, p, h});
                    };
                    for (float sign : {1.f, -1.f}) {
                        for (float x : {0.f, real(1), real(0x007fffff), real(0x00800000),
                                        real(0x00800001), .0001f, .004f}) {
                            around(-sign*x, [&](float f) { add(f, sign*x); });
                        }
                    }
                    for (float a : {0.f, -0.f})
                        for (float b : {0.f, -0.f})
                            add(a, b);
                    around(.00002f, [&](float k) { add(.001f, .001f, k); });
                    for (float k : {8.f, 500.f, 32768.f}) {
                        around(.001f * std::pow(.00002f/k, 1.f/p), [&](float x) { add(x, x, k); });
                    }
                    for (float edge : {.18f, 1.9f}) {
                        around((edge-1)*dt/h, [&](float diff) {
                            add(std::max(diff, 0.f), std::max(-diff, 0.f));
                        });
                    }
                    around(.00001f/1000, [&](float x) { add(x, x); });
                    around(950.f*c, [&](float f) { add(f, 0, 32768.f); });
                    // Invert the first update at equal displacements, damp = 1.
                    const float slopeTerm = c*(500*p + h/dt);
                    if (950*slopeTerm < 1) {
                        around(950.f/(1-950*slopeTerm), [&](float k) { add(.001f, .001f, k); });
                    }
                }
            }
        }
    }
    return inputs;
}

enum Target { midpoint, residual, low, high, floorMM, bracket, update, targets };
struct Coverage {
    int sides[targets][3]{};
    void record(Target t, float x, float threshold) {
        ++sides[t][x < threshold ? 0 : x == threshold ? 1 : 2];
    }
    void visit(Contact x) {
        const auto [f, a, c, dt, k, p, h] = x;
        float m = .5f*(f+a);
        record(midpoint, m, 0.f);
        if (!(m > 0))
            return;
        float mm = 1000*m;
        float raw = 1 + h*((f-a)/dt);
        float damp = std::clamp(raw, .18f, 1.9f);
        float spring = k*std::pow(mm, p);
        float r = spring*damp;
        record(low, raw, .18f);
        record(high, raw, 1.9f);
        record(floorMM, mm, .00001f);
        record(bracket, 2*m/c, 950.f);
        record(residual, r, .00002f);
        if (r < .00002f || 2*m/c < 950.f)
            return;
        float slope = 1 + spring*c*(500*p*damp/std::max(.00001f, mm) +
                                    (damp > .18f && damp < 1.9f ? h/dt : 0.f));
        record(update, r/slope, 950.f);
    }
};

struct Stats {
    int empty{}, single{}, seven{}, stalls{}, limit{}, zero{};
    void add(Result a) {
        empty += a.iterations == 0;
        single += a.iterations == 1;
        seven += a.iterations == 7;
        stalls += a.stalls;
        limit += a.force == cap;
        zero += (a.force & 0x7fffffff) == 0;
    }
};

bool valid(Result r) {
    return (r.force <= cap || r.force == 0x80000000) && r.force == r.plain &&
           0 <= r.iterations && r.iterations <= 7 && 0 <= r.stalls && r.stalls <= 1;
}

void print(Result r) {
    std::printf(",%08x,%08x,%d,%d", r.force, r.plain, r.iterations, r.stalls);
}

void run(const Inputs &inputs, const char *name, Bits control, bool checkEdges, bool mutate = false) {
    Coverage cover;
    Stats stats;
    int failures = 0;
    for (size_t i = 0; i < inputs.size(); ++i) {
        const auto &x = inputs[i];
        _mm_setcsr(control);
        Result a = base(x);
        Bits afterA = _mm_getcsr() & ~63u;
        _mm_setcsr(control);
        Result b = mutate ? mutant(x) : first(x);
        Bits afterB = _mm_getcsr() & ~63u;
        stats.add(a);
        if (a != b || !valid(a) || !valid(b) || afterA != control || afterB != control) {
            if (!failures) {
                std::printf("difference,%s,%04x,%zu", name, control, i);
                for (float f : {x.freeCompression, x.compression, x.compliance, x.dt,
                                x.stiffnessN, x.power, x.hysteresis})
                    std::printf(",%08x", bits(f));
                print(a);
                print(b);
                std::printf(",%04x,%04x\n", afterA, afterB);
            }
            ++failures;
        }
        if (checkEdges)
            cover.visit(x);
    }
    _mm_setcsr(normal);
    std::printf("summary,%s,%04x,%zu,%d,%d,%d,%d,%d,%d,%d", name, control, inputs.size(),
                failures, stats.empty, stats.single, stats.seven, stats.stalls, stats.limit, stats.zero);
    if (checkEdges)
        for (auto &row : cover.sides)
            for (int count : row)
                std::printf(",%d", count);
    std::putchar('\n');
}
}

int main() {
    const auto saved = _mm_getcsr();
    _mm_setcsr(normal);
    auto million = original();
    auto edges = boundaries();
    run({{.001f, .001f, 0x1p-26f, 1.f/96000, .00002f, 2.35f, .0625f}}, "mutant", normal, true, true);
    for (Bits rounding : {0u, 0x2000u, 0x4000u, 0x6000u})
        for (Bits flags : {0u, 0x40u, 0x8000u, 0x8040u}) {
            run(million, "original", normal | rounding | flags, false);
            run(edges, "edges", normal | rounding | flags, true);
        }
    _mm_setcsr(saved);
}
