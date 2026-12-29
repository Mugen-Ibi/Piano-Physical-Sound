// Windows x64 full-engine probe. Input, wire format and exclusions: docs/architecture/capacity.md
#ifdef CAPACITY_A0
#include "piano.h"
#else
#include <atelier/piano.h>
#ifdef CAPACITY_A04
#include "platform/cpu.h"
#endif
#endif
#include <Windows.h>
#include <psapi.h>
#include <fcntl.h>
#include <io.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <string_view>
#include <vector>

namespace {
using U = unsigned long long;
struct Traffic {
    U calls{}, bytes{}, frees{};
};
thread_local Traffic traffic;

void *checked(void *p, size_t n) {
    if (!p)
        throw std::bad_alloc();
    ++traffic.calls;
    traffic.bytes += n;
    return p;
}
void release(void *p, bool aligned = false) noexcept {
    traffic.frees += p != nullptr;
    if (aligned)
        _aligned_free(p);
    else
        std::free(p);
}
U qpc() {
    LARGE_INTEGER t;
    if (!QueryPerformanceCounter(&t))
        std::abort();
    return t.QuadPart;
}
U cycles() {
    ULONG64 count;
    if (!QueryThreadCycleTime(GetCurrentThread(), &count))
        std::abort();
    return count;
}
U cpu() {
    FILETIME start, stop, kernel, user;
    if (!GetThreadTimes(GetCurrentThread(), &start, &stop, &kernel, &user))
        std::abort();
    return ((U(kernel.dwHighDateTime) + user.dwHighDateTime) << 32) + kernel.dwLowDateTime + user.dwLowDateTime;
}
PROCESS_MEMORY_COUNTERS_EX memory() {
    PROCESS_MEMORY_COUNTERS_EX m{};
    if (!GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS *>(&m), sizeof(m)))
        std::abort();
    return m;
}
void report(const char *key, const PROCESS_MEMORY_COUNTERS_EX &m) {
    std::printf(",\"%s\":[%zu,%zu,%zu,%lu]", key, m.WorkingSetSize, m.PeakWorkingSetSize, m.PrivateUsage,
                m.PageFaultCount);
}
void report(const char *key, Traffic t) {
    std::printf(",\"%s\":[%llu,%llu,%llu]", key, t.calls, t.bytes, t.frees);
}
struct Event {
    int frame, type, a, b;
    bool valid() const {
        if (b < 0 || b > 127)
            return false;
        if (type == 2)
            return a == 64 || a == 66 || a == 67;
        return (type == 0 || (type == 1 && b)) && a >= 21 && a <= 108;
    }
};
struct Sample {
    U ticks, cycles;
};
static_assert(sizeof(Sample) == 16 && sizeof(float) == 4);

// Controlled interference outside individual call timers. Not a hardware miss counter.
void touch(volatile unsigned char *p, size_t bytes) {
    for (size_t i = 0; i < bytes; i += 64)
        p[i] = static_cast<unsigned char>(p[i] + 1);
}
} // namespace

void *operator new(size_t n) { return checked(std::malloc(n ? n : 1), n); }
void *operator new[](size_t n) { return ::operator new(n); }
void *operator new(size_t n, std::align_val_t a) { return checked(_aligned_malloc(n ? n : 1, size_t(a)), n); }
void *operator new[](size_t n, std::align_val_t a) { return ::operator new(n, a); }
void operator delete(void *p) noexcept { release(p); }
void operator delete[](void *p) noexcept { release(p); }
void operator delete(void *p, size_t) noexcept { release(p); }
void operator delete[](void *p, size_t) noexcept { release(p); }
void operator delete(void *p, std::align_val_t) noexcept { release(p, true); }
void operator delete[](void *p, std::align_val_t) noexcept { release(p, true); }
void operator delete(void *p, size_t, std::align_val_t) noexcept { release(p, true); }
void operator delete[](void *p, size_t, std::align_val_t) noexcept { release(p, true); }

int main(int argc, char **argv) {
    if (argc != 2 || _setmode(_fileno(stdout), _O_BINARY) == -1)
        return 2;
    const std::string_view backend = argv[1];
    int rate, block, blocks, kib, count;
    if (scanf_s("%d%d%d%d%d", &rate, &block, &blocks, &kib, &count) != 5 ||
        rate < 44100 || rate > 96000 || block < 1 || block > 1024 || blocks < 1 || blocks > 1000000 ||
        block * blocks > 30000000 || kib < 0 || kib > 65536 || count < 0 || count > 1000000)
        return 2;
    std::vector<Event> events(count);
    int previous = 0;
    for (auto &e : events) {
        if (scanf_s("%d%d%d%d", &e.frame, &e.type, &e.a, &e.b) != 4 || !e.valid() ||
            e.frame < previous || e.frame >= block * blocks)
            return 2;
        previous = e.frame;
    }
    LARGE_INTEGER hz;
    if (!QueryPerformanceFrequency(&hz))
        return 3;
    std::vector<unsigned char> interference(1024 * kib);
    std::vector<Sample> samples(blocks);
    std::vector<float> signal(size_t(block) * blocks * 2, NAN);
    const auto before = memory();
    traffic = {};
    const U init = qpc();
#if defined(CAPACITY_A0) || defined(CAPACITY_A04)
#ifdef CAPACITY_A0_SSE
    const bool wide = false;
#elif defined(CAPACITY_A0)
    const bool wide = IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE) != 0;
#else
    const bool wide = piano::platform::avx2();
#endif
    auto piano = std::make_unique<piano::Piano>(rate);
#else
    const auto requested = backend == "avx2" ? piano::Backend::AVX2 : piano::Backend::SSE2;
    if (!piano::available(requested))
        return 77;
    auto piano = std::make_unique<piano::Piano>(rate, requested);
    const bool wide = piano->diagnostics().backend == piano::Backend::AVX2;
#endif
    if (backend != (wide ? "avx2" : "sse2"))
        return 77;
    const U initTicks = qpc() - init;
    const auto construction = traffic;
    const auto ready = memory();
    size_t index = 0;
    float *out = signal.data();
    traffic = {};
    const U cpuStart = cpu(), start = qpc();
    for (int j = 0; j < blocks; ++j) {
        if (kib)
            touch(interference.data(), interference.size());
        const U t = qpc(), c = cycles();
        int pos = j * block, end = pos + block;
        while (pos < end) {
            while (index < events.size() && events[index].frame == pos) {
                const auto &e = events[index++];
                if (e.type == 1)
                    piano->noteOn(e.a, e.b);
                else if (!e.type)
                    piano->noteOff(e.a);
                else
                    piano->control(e.a, e.b);
            }
            const int n = (index < events.size() ? std::min(end, events[index].frame) : end) - pos;
            piano->render(out, n);
            out += n * 2;
            pos += n;
        }
        const U used = cycles() - c;
        samples[j] = {qpc() - t, used};
    }
    const U ticks = qpc() - start, cpuTime = cpu() - cpuStart;
    const auto playback = traffic;
    const auto done = memory();
    // Match callback instrumentation on the same thread after the final
    // memory snapshot, without affecting playback or its first callback.
    std::vector<Sample> empty(1024);
    for (auto &s : empty) {
        const U t = qpc(), c = cycles();
        const U used = cycles() - c;
        s = {qpc() - t, used};
    }
    traffic = {};
    piano.reset();
    const auto destruction = traffic;
    if (index != events.size() || out != signal.data() + signal.size())
        return 4;
    float peak = 0;
    for (float x : signal) {
        if (!std::isfinite(x) || std::abs(x) > .991f)
            return 5;
        peak = std::max(peak, std::abs(x));
    }
    std::printf("{\"msvc\":%d,\"backend\":\"%s\",\"hz\":%lld,\"thread_id\":%lu,\"cpu100\":%llu,"
                "\"loop_ticks\":%llu,\"init_ticks\":%llu,\"peak\":%.9g",
                _MSC_FULL_VER, argv[1], hz.QuadPart, GetCurrentThreadId(), cpuTime, ticks, initTicks, peak);
    report("construction", construction);
    report("playback", playback);
    report("destruction", destruction);
    report("before", before);
    report("ready", ready);
    report("done", done);
    std::printf("}\n");
    if (std::fwrite(samples.data(), sizeof(Sample), samples.size(), stdout) != samples.size() ||
        std::fwrite(empty.data(), sizeof(Sample), empty.size(), stdout) != empty.size() ||
        std::fwrite(signal.data(), sizeof(float), signal.size(), stdout) != signal.size() ||
        std::fflush(stdout))
        return 6;
}
