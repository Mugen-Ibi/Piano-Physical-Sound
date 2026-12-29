// Never linked into a timed executable. Trace algorithmic buffer access
// and workload coverage in a separate, bit-checked MSVC C++ run.
#define receive countedReceiver
#define hammer countedHammer
#include "receiver.cpp"
#include "contact.cpp"
#undef hammer
#undef receive

#include <cstdint>
#include <cstdio>

namespace {
using U = unsigned long long;
struct Stats {
    U pairs, singles, steps, solves, nonzero, saturated, bytes, references, misses;
    U lines[64][8];
};
Stats stats;
// A stand-in address range for two Drive objects. No compiler spill estimates.
alignas(64) float scratch[2][2][64];
}

void clearStats() { stats = {}; }

void writeStats() {
    auto &s = stats;
    std::fprintf(stderr, "{\"pairs\":%llu,\"singles\":%llu,\"course_frames\":%llu,"
                         "\"solves\":%llu,\"nonzero\":%llu,\"saturated\":%llu,"
                         "\"buffer_bytes\":%llu,\"model_line_refs\":%llu,\"model_misses\":%llu}\n",
                 s.pairs, s.singles, s.steps, s.solves, s.nonzero, s.saturated, s.bytes, s.references, s.misses);
}

// Logical data only. 32 KiB, 64-byte lines, 8 ways, true LRU, write-allocate.
// No prefetch, code, stack spills, other DSP, interference or OS activity.
void touch(const void *p, size_t bytes) {
    stats.bytes += bytes;
    U addr = reinterpret_cast<std::uintptr_t>(p);
    for (U line = addr / 64; line <= (addr + bytes - 1) / 64; ++line) {
        auto &set = stats.lines[line % 64];
        ++stats.references;
        int way = 0;
        while (way < 8 && set[way] != line)
            ++way;
        if (way == 8) {
            ++stats.misses;
            way = 7;
        }
        for (; way > 0; --way)
            set[way] = set[way - 1];
        set[0] = line;
    }
}

extern "C" void receive(const Job *jobs, int count, const Bridge *bridge, int n, float *sym, float *bass) {
    stats.pairs += count == 2;
    stats.singles += count == 1;
    stats.steps += count * n;
    for (int k = 0; k < count; ++k) {
        const Job &j = jobs[k];
        for (int end = 0; end < n;) {
            end = std::min(end + 8, n);
            int i = end - 8;
            for (auto p : {j.local, bridge->common, bridge->contrast, j.height, j.clearance,
                           j.pressure, bridge->contact})
                touch(p + i, 32);
            for (auto &a : scratch[k])
                touch(a + i, 32);
        }
    }
    for (int k = 0; k < count; ++k) {
        touch(jobs[k].lo, 80);
        touch(jobs[k].hi, 80);
    }
    for (int i = 0; i < n; ++i) {
        for (int k = 0; k < count; ++k)
            for (auto &a : scratch[k])
                touch(a + i, 4);
        for (auto p : {sym, bass}) {
            touch(p + i, 4);
            touch(p + i, 4);
        }
    }
    for (int k = count - 1; k >= 0; --k) {
        touch(jobs[k].lo, 32);
        touch(jobs[k].hi, 32);
    }
    countedReceiver(jobs, count, bridge, n, sym, bass);
}

extern "C" float hammer(float freeCompression, float compression, float compliance, float dt,
                        float hysteresis, float stiffnessN, float power) {
    float force = countedHammer(freeCompression, compression, compliance, dt, hysteresis, stiffnessN, power);
    ++stats.solves;
    stats.nonzero += force > 0;
    stats.saturated += force == 950.f;
    return force;
}
