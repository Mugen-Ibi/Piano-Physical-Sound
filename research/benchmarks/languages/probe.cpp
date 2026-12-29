// A02 offline work probe, Windows x64. No I/O in a timed region.
#include "abi.h"
#include "passive.h"
#include "piano.h"
#include <Windows.h>
#include <Psapi.h>
#include <fcntl.h>
#include <io.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <vector>

#ifdef A02_COUNTERS
void clearStats();
void writeStats();
void touch(const void *p, size_t bytes);
#endif

namespace {
using namespace piano::physics;
using U = std::uint64_t;
thread_local U allocations;
void *checked(void *p) {
    if (!p)
        throw std::bad_alloc();
    ++allocations;
    return p;
}
U qpc() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}
U cycles() {
    ULONG64 c;
    if (!QueryThreadCycleTime(GetCurrentThread(), &c))
        std::abort();
    return c;
}
U cpu() {
    FILETIME start, end, kernel, user;
    if (!GetThreadTimes(GetCurrentThread(), &start, &end, &kernel, &user))
        std::abort();
    return (U(kernel.dwHighDateTime) << 32) + kernel.dwLowDateTime +
           (U(user.dwHighDateTime) << 32) + user.dwLowDateTime;
}
PROCESS_MEMORY_COUNTERS_EX memory() {
    PROCESS_MEMORY_COUNTERS_EX m{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS *>(&m), sizeof(m)))
        std::abort();
    return m;
}

struct Scenario {
    int rate, n, voices, style, blocks;
};

struct PianoRun {
    piano::Piano instrument;
    int n, voices, style, interval, index = 0, next = 0;
    explicit PianoRun(Scenario s)
        : instrument(s.rate), n(s.n), voices(s.voices), style(s.style),
          interval(s.rate / (s.style == 3 ? 128 : 32)) {}
    void event() {
        if (style == 1 || style == 3) {
            // Predetermined actuator commands including partial pedal and latch.
            constexpr int levels[] = {0, 50, 76, 127, 89, 67, 50, 18};
            instrument.control(64, levels[index % 8]);
            instrument.control(66, index % 11 < 3 ? 127 : 0);
            instrument.control(67, (index * 17) % 128);
        } else if (!index) {
            instrument.control(64, style == 2 ? 127 : 0);
        }
        for (int k = 0; k < voices; ++k) {
            int key = 21 + (39 + k * 37) % 88;
            if (index % 4 == 0)
                instrument.noteOn(key, 1 + (index * 41 + k * 23 + 81) % 127);
            if (index % 4 == 3)
                instrument.noteOff(key);
        }
        next = ++index * interval;
    }
    void run(int block, float *out) {
        int pos = block * n, end = pos + n;
        while (pos < end) {
            if (pos == next)
                event();
            int frames = std::min(end, next) - pos;
            instrument.render(out, frames);
            out += 2 * frames;
            pos += frames;
        }
    }
    void finish(float *) const {}
};

struct Random {
    unsigned state = 573175;
    float next() {
        state = 1664525u * state + 1013904223u;
        return float(state >> 8) / 16777216.f;
    }
};

struct Tuned : PassiveModes {
#include "a0_tune.inc"
};

struct ReceiverRun {
    BridgeField field;
    ReceiverSupport support[3]{};
    Tuned modes[88][2]{};
    ReceiverInput jobs[88]{};
    int n, voices;
    explicit ReceiverRun(Scenario s) : n(s.n), voices(s.voices) {
        Random random;
        for (int i = 0; i < n; ++i) {
            field.contact[i] = .01f * random.next();
            support[0].set(i, 1.f);
            support[1].set(i, 0.f);
            support[2].set(i, .15f + .7f * i / float(n));
        }
        const float dt = 1.f / s.rate;
        for (int k = 0; k < voices; ++k) {
            // Exercise both sums even in one-course/edge fixtures.
            int key = voices <= 2 ? 41 + 4 * k : 21 + (39 + k * 37) % 88;
            float location = 1 - ease((key - 35.f) / 16.f);
            for (int i = 0; i < n; ++i) {
                float own = .2f * random.next() - .1f;
                field.local[k][i] = own;
                field.common[i] += own;
                field.contrast[i] += (2 * location - 1) * own;
            }
            modes[k][0].tune(key, 1, dt);
            modes[k][1].tune(key, 5, dt);
            const int pedal = voices <= 2 ? 2 * k : s.style == 2 ? 0 : k % 3;
            jobs[k] = {&modes[k][0], &modes[k][1], &support[pedal], field.local[k].data(),
                       location, damperLoss(key, dt)};
        }
    }
    void run(int, float *out) {
        for (int k = 0; k < voices; k += 2)
            receiveAVX(jobs + k, std::min(2, voices - k), field, n, out, out + n);
    }
    void finish(float *out) const {
        // Hash the persistent state as well as both accumulated output buffers.
        for (int k = 0; k < voices; ++k)
            for (auto &mode : modes[k]) {
                _mm_storeu_ps(out, mode.x);
                _mm_storeu_ps(out + 4, mode.v);
                out += 8;
            }
    }
};

struct ContactRun {
    struct Input {
        float free, compression, compliance, dt, hysteresis, stiffness, power;
    };
    int count;
    std::vector<Input> stream;
    explicit ContactRun(Scenario s) : count(s.n * s.voices), stream(8 * count) {
        Random random;
        const float dt = 1.f / s.rate;
        for (auto &v : stream) {
            const float depth = .0001f + .0012f * random.next();
            const float speed = 24.f * random.next() - 12.f;
            const float selector = random.next();
            float gap = selector < (s.style == 0 ? .75f : s.style == 1 ? .25f : 0.f) ? -depth : depth;
            if (s.style == 2 && selector < .0625f)
                gap = .006f; // include saturation, not a physical calibration
            v = {gap + speed * dt, gap, dt * dt * (90.f + 600.f * random.next()), dt,
                 .03f + .09f * random.next(), 15.f + 185.f * random.next(), 1.24f + 1.8f * random.next()};
        }
    }
    void run(int block, float *out) const {
        const Input *in = stream.data() + count * (block % 8);
        for (int i = 0; i < count; ++i) {
            auto &v = in[i];
#ifdef A02_COUNTERS
            touch(&v, sizeof(v));
            touch(&out[i], sizeof(float));
#endif
            out[i] = hammer(v.free, v.compression, v.compliance, v.dt, v.hysteresis, v.stiffness, v.power);
        }
    }
    void finish(float *) const {}
};

template <typename Test> int measure(Scenario s, int stride, int tail, bool piano) {
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    std::vector<U> ticks(s.blocks);
    std::vector<float> output(size_t(stride) * s.blocks + tail);
    unsigned saved = _mm_getcsr();
    if (!piano)
        _mm_setcsr(saved | 0x8040u);
    {
        Test warm(s);
        std::vector<float> scratch(64 * stride);
        for (int j = 0; j < 64; ++j)
            warm.run(j, scratch.data() + j * stride);
    }
    Test test(s);
#ifdef A02_COUNTERS
    clearStats();
#endif
    auto before = memory();
    float *dst = output.data();
    U alloc = allocations, cpuStart = cpu(), cycleStart = cycles(), start = qpc();
    for (int j = 0; j < s.blocks; ++j) {
        U t = qpc();
        test.run(j, dst);
        ticks[j] = qpc() - t;
        dst += stride;
    }
    U wall = qpc() - start, consumed = cycles() - cycleStart, cpuTime = cpu() - cpuStart;
    U delta = allocations - alloc;
    auto after = memory();
#ifdef A02_COUNTERS
    writeStats();
#endif
    test.finish(dst);
    _mm_setcsr(saved);
    for (float v : output)
        if (!std::isfinite(v) || (piano && std::abs(v) > .991f))
            return 3;
    U overhead[1024];
    U total = 0;
    for (U &x : overhead) {
        U t = qpc();
        x = qpc() - t;
        total += x;
    }
    std::sort(std::begin(overhead), std::end(overhead));
    const U header[] = {U(freq.QuadPart), wall, consumed, cpuTime, delta, before.WorkingSetSize,
                        after.WorkingSetSize, after.PeakWorkingSetSize, after.PrivateUsage,
                        overhead[511], saved, output.size(), total, overhead[1013]};
    if (_setmode(_fileno(stdout), _O_BINARY) < 0 ||
        fwrite(header, sizeof(header), 1, stdout) != 1 ||
        fwrite(ticks.data(), sizeof(U), ticks.size(), stdout) != ticks.size() ||
        fwrite(output.data(), sizeof(float), output.size(), stdout) != output.size())
        return 4;
    return 0;
}
} // namespace

void *operator new(size_t n) { return checked(std::malloc(n ? n : 1)); }
void *operator new[](size_t n) { return ::operator new(n); }
void *operator new(size_t n, std::align_val_t a) { return checked(_aligned_malloc(n ? n : 1, size_t(a))); }
void *operator new[](size_t n, std::align_val_t a) { return ::operator new(n, a); }
void operator delete(void *p) noexcept { std::free(p); }
void operator delete[](void *p) noexcept { std::free(p); }
void operator delete(void *p, size_t) noexcept { std::free(p); }
void operator delete[](void *p, size_t) noexcept { std::free(p); }
void operator delete(void *p, std::align_val_t) noexcept { _aligned_free(p); }
void operator delete[](void *p, std::align_val_t) noexcept { _aligned_free(p); }
void operator delete(void *p, size_t, std::align_val_t) noexcept { _aligned_free(p); }
void operator delete[](void *p, size_t, std::align_val_t) noexcept { _aligned_free(p); }

int main(int argc, char **argv) {
    if (argc != 8)
        return 2;
    char mode = argv[1][0];
    Scenario s{std::atoi(argv[2]), std::atoi(argv[3]), std::atoi(argv[4]),
               std::atoi(argv[5]), std::atoi(argv[6])};
    int cpuIndex = std::atoi(argv[7]);
    if (s.rate < 44100 || s.rate > 96000 || s.n < 8 || s.n > 128 || s.voices < 1 || s.voices > 88 ||
        s.style < 0 || s.style > 3 || s.blocks < 1 || s.blocks > 65536 || cpuIndex < 0 || cpuIndex >= 64 ||
        (mode != 'p' && s.n > 64))
        return 2;
    if (!IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE) ||
        !SetThreadAffinityMask(GetCurrentThread(), DWORD_PTR(1) << cpuIndex))
        return 77;
    if (mode == 'p')
        return measure<PianoRun>(s, 2 * s.n, 0, true);
    if (mode == 'r')
        return measure<ReceiverRun>(s, 2 * s.n, 16 * s.voices, false);
    if (mode == 'h')
        return measure<ContactRun>(s, s.n * s.voices, 0, false);
    return 2;
}
