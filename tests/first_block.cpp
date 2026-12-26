// R31 callback and direct bank probe. All input is synthetic.
// The full model and direct/trace variants are separate executables.
#include "piano.h"
#include "strings.h"
#include <Windows.h>
#include <immintrin.h>
#include <intrin.h>
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#ifdef FIRST_SPLIT
extern unsigned long long bankCycles;
#endif

namespace {
using U = unsigned long long;
using namespace piano::physics;
constexpr int testRate = 96000;
constexpr int testLength = 6144;
constexpr int pre = 1152;
constexpr int release = 960;
constexpr int phases = 5;

U cycles() {
    ULONG64 x{};
    if (!QueryThreadCycleTime(GetCurrentThread(), &x))
        std::abort();
    return x;
}
U wall() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}
bool save(const char *path, const void *p, size_t bytes) {
    FILE *file{};
    if (fopen_s(&file, path, "wb"))
        return false;
    bool ok = std::fwrite(p, 1, bytes, file) == bytes;
    return !std::fclose(file) && ok;
}

#ifdef FIRST_SLICES
// Baseline attribution only. Rotate the phase over 31 warm runs so each
// key/sample is observed once. Independent of the force replay probe.
struct Slice {
    U ticks[4]{};
    unsigned aux[4]{};
    int impact{}, empty{};
    template<int I> __forceinline void stamp() {
        ticks[I] = __rdtscp(&aux[I]);
        _mm_lfence();
    }
};
static_assert(sizeof(Slice) == 56);
int sampleIn = INT_MAX;
Slice *nextSlice{};
#endif
struct Measure {
    U ticks{}, thread{};
    void add(U t, U c) {
        thread += cycles() - c;
        ticks += wall() - t;
    }
};
struct Trial {
    Measure press, block[phases], pairedClocks;
#ifdef FIRST_SPLIT
    U inner[phases]{};
#endif
};
int phase(int pos) {
    return pos == 0 ? 0 : pos < 384 ? 1 : pos < 1152 ? 2 : pos < 4992 ? 3 : 4;
}

#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
struct Event {
    float prediction, force;
    int midi, iterations;
};
static_assert(sizeof(Event) == 16);
std::vector<Event> tape;
size_t cursor{};
int bypass{};
struct Window {
    size_t start{}, end{};
};
#endif
} // namespace

#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
#include "first_strings.cpp"
#elif defined(FIRST_SLICES)
#include "slices.cpp"
#elif !defined(FIRST_FULL)
#include "strings.cpp"
#endif

int main(int argc, char **argv) {
    if (argc != 8)
        return 2;
    const int keys = std::atoi(argv[1]), block = std::atoi(argv[2]), scenario = std::atoi(argv[3]);
    const int count = std::atoi(argv[4]), mode = std::atoi(argv[5]);
    if (keys < 1 || keys > 88 || (block != 32 && block != 64 && block != 192) ||
        scenario < 0 || scenario > 2 || count < 1 || count > 128 || mode < 0 || mode > 3)
        return 2;
    if (!IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        return 77;
    LARGE_INTEGER hz;
    QueryPerformanceFrequency(&hz);
    std::vector<Trial> trials(count);
    const bool repeat = scenario > 0;
    [[maybe_unused]] const float soft = scenario == 2 ? 90 / 127.f : 0;
    const int velocity = scenario == 2 ? 116 : 82;
    const int lead = repeat ? pre + release : 0;
#ifdef FIRST_FULL
    std::vector<float> audio(2 * (lead + testLength));
    piano::Piano model(testRate);
#else
    std::vector<float> audio(4 * (lead + testLength));
    std::array<float, BridgeField::frames> lift{};
    auto bank = std::make_unique<Bank>(testRate);
#endif
    std::vector<float> previous(audio.size());
#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
    tape.resize(size_t(keys) * (lead + testLength));
    Window windows[phases]{};
    size_t events{};
#ifdef FIRST_REPLAY
    bypass = mode;
    FILE *in{};
    if (fopen_s(&in, argv[7], "rb"))
        return 3;
    events = std::fread(tape.data(), sizeof(Event), tape.size(), in);
    if (!events || std::fgetc(in) != EOF || std::fclose(in))
        return 3;
#endif
#endif
#ifdef FIRST_SLICES
    if (count != 32)
        return 8;
    const size_t expected = keys * block;
    std::vector<Slice> slices(expected + 1024);
    nextSlice = slices.data();
#endif
    const unsigned saved = _mm_getcsr();
#ifndef FIRST_FULL
    _mm_setcsr(saved | 0x8040u);
#endif
    for (int t = 0; t < count; ++t) {
        auto &trial = trials[t];
#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
        cursor = 0;
#endif
        if (t) {
#ifdef FIRST_FULL
            model.reset();
            model.control(67, 0);
#else
            bank->reset();
#endif
            std::fill(audio.begin(), audio.end(), 0.f);
        }
        auto trigger = [&](bool first, bool up) {
            for (int i = 0; i < keys; ++i) {
                int k = i * 37 % 88;
#ifdef FIRST_FULL
                if (up)
                    model.noteOff(k + 21);
                else
                    model.noteOn(k + 21, first ? 82 : velocity);
#else
                if (up)
                    bank->dampers[k].held = false;
                else
                    bank->strike(k, float(first ? 82 : velocity), first ? 0.f : soft, 1);
#endif
            }
        };
        auto render = [&](int pos, int n) {
#ifdef FIRST_FULL
            model.render(audio.data() + pos * 2, n);
#else
            while (n > 0) {
                int size = std::min(n, BridgeField::frames);
                float *left = audio.data() + pos;
                const int stride = lead + testLength;
                bank->block(left, left + stride, size, lift.data(), left + stride * 2, left + stride * 3);
                n -= size;
                pos += size;
            }
#endif
        };
        if (repeat) {
            trigger(true, false);
            render(0, pre);
            trigger(false, true);
            render(pre, release);
        }
#ifdef FIRST_FULL
        if (scenario == 2)
            model.control(67, 90);
#endif
        U w = wall(), c = cycles();
        trigger(false, false);
        trial.press.add(w, c);
        for (int pos = 0; pos < testLength; pos += block) {
            int ix = phase(pos);
#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
            if (pos == 0 || phase(pos - block) != ix)
                windows[ix].start = cursor;
#endif
#ifdef FIRST_SPLIT
            bankCycles = 0;
#endif
#ifdef FIRST_SLICES
            if (t && !pos)
                sampleIn = t;
#endif
            w = wall();
            c = cycles();
            render(lead + pos, block);
            trial.block[ix].add(w, c);
#ifdef FIRST_SLICES
            sampleIn = INT_MAX;
#endif
#ifdef FIRST_SPLIT
            trial.inner[ix] += bankCycles;
#endif
#if defined(FIRST_RECORD) || defined(FIRST_REPLAY)
            windows[ix].end = cursor;
#endif
        }
        for (int i = 0; i < 16; ++i) {
            w = wall();
            c = cycles();
            trial.pairedClocks.add(w, c);
        }
#ifdef FIRST_RECORD
        events = cursor;
#elif defined(FIRST_REPLAY)
        if (cursor != events)
            return 4;
#endif
        if (!t)
            previous = audio;
        else if (std::memcmp(previous.data(), audio.data(), audio.size() * sizeof(float)))
            return 5;
    }
#ifdef FIRST_SLICES
    if (nextSlice != slices.data() + expected)
        return 9;
    for (size_t i = expected; i < slices.size(); ++i) {
        auto &z = slices[i];
        z.empty = 1;
        z.stamp<0>();
        z.stamp<1>();
        z.stamp<2>();
        z.stamp<3>();
    }
    if (!save(argv[7], slices.data(), slices.size() * sizeof(Slice)))
        return 10;
#endif
    _mm_setcsr(saved);
    for (float x : audio) {
        if (!std::isfinite(x))
            return 6;
#ifdef FIRST_FULL
        if (std::abs(x) > .991f)
            return 6;
#endif
    }
    if (!save(argv[6], audio.data(), audio.size() * sizeof(float)))
        return 7;
    std::printf("%lld %d\n", hz.QuadPart, count);
    for (const auto &trial : trials) {
        auto print = [](const Measure &m) { std::printf("%llu %llu ", m.thread, m.ticks); };
        print(trial.press);
        for (const auto &m : trial.block)
            print(m);
        print(trial.pairedClocks);
#ifdef FIRST_SPLIT
        for (auto n : trial.inner)
            std::printf("%llu ", n);
#endif
        std::printf("\n");
    }
#ifdef FIRST_RECORD
    if (!save(argv[7], tape.data(), events * sizeof(Event)))
        return 8;
    for (auto w : windows)
        std::printf("%zu %zu\n", w.start, w.end);
#endif
}
