// Offline action probe. No audio device or recorded input. See docs/rd07/fastaction.md.
#include "atelier/piano.h"
#include <Windows.h>
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <malloc.h>
#include <new>
#include <string_view>
#include <vector>

namespace {
using U = unsigned long long;
struct Requests {
    size_t calls{}, bytes{}, first{};
};
thread_local Requests requests;
void *checked(void *p, size_t n) {
    if (!p)
        throw std::bad_alloc();
    if (!requests.calls++)
        requests.first = n;
    requests.bytes += n;
    return p;
}
U cycles() {
    ULONG64 count;
    if (!QueryThreadCycleTime(GetCurrentThread(), &count))
        std::abort();
    return count;
}
U clockTicks() {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    return t.QuadPart;
}
struct Sample {
    U ticks, count;
};
template <typename F> Sample timeCall(F fn) {
    const U t = clockTicks(), c = cycles();
    fn();
    const U used = cycles() - c;
    return {clockTicks() - t, used};
}
struct Trial {
    Sample press, release, landing;
};
int key(int i) {
    return 21 + (37 * i) % 88;
}
int holdFrames(int rate, int block) {
    return ((rate / 80 + block - 1) / block) * block;
}
int travel(int rate) {
    return int(std::lround(.036f / (1.f / rate)));
}

// Continuously running engine. A single-frame probe times just the two
// groups of MIDI events and the render call on the exact landing sample.
// Ordinary blocks include both the event group and its first render call.
void measure(piano::Piano &p, float *dst, std::vector<Trial> &trials, int rate, int block, int keys) {
    const int hold = holdFrames(rate, block);
    const int fall = travel(rate) / block * block;
    auto render = [&](int n) {
        p.render(dst, n);
        dst += 2 * n;
    };
    const int immediate = block == 1 ? 0 : block;
    for (auto &t : trials) {
        t.press = timeCall([&] {
            for (int i = 0; i < keys; ++i)
                p.noteOn(key(i), 82);
            if (immediate)
                render(immediate);
        });
        render(hold - immediate);
        t.release = timeCall([&] {
            for (int i = 0; i < keys; ++i)
                p.noteOff(key(i));
            if (immediate)
                render(immediate);
        });
        render(fall - immediate);
        t.landing = timeCall([&] { render(block); });
    }
}

// Deliberately synthetic input. Events retain their sample indices under
// different render partitions, including catches at the travel boundary.
int verify(piano::Piano &p, std::vector<float> &audio, int rate, int block) {
    int frames = 0;
    auto play = [&](int n) {
        if (size_t(2 * (frames + n)) > audio.size())
            std::abort();
        while (n > 0) {
            const int count = std::min(n, block);
            p.render(audio.data() + 2 * frames, count);
            frames += count;
            n -= count;
        }
    };
    const int fall = travel(rate);
    for (int velocity : {1, 64, 127}) {
        for (int i = 0; i < 88; ++i)
            p.noteOn(key(i), velocity);
        play(rate / 50);
        for (int i = 0; i < 88; ++i)
            p.noteOff(key(i));
        play(2 * fall);
    }
    p.reset();
    for (int i = 0; i < 352; ++i) {
        if (i % 22 == 0) {
            p.control(64, (i * 13) % 128);
            p.control(66, (i / 22) % 2 ? 127 : 0);
            p.control(67, (i * 7) % 128);
            piano::Params params;
            params.dynamics = i % 44 ? .6f : 1.4f;
            params.brightness = i % 44 ? 1.5f : .5f;
            p.setParams(params);
        }
        p.noteOn(key(i), 1 + i * 29 % 127);
        play(rate / 500);
        p.noteOff(key(i));
        play(rate / 1000);
    }
    p.control(121, 0);
    play(2 * fall);
    p.setParams({});
    p.control(120, 0);
    for (int midi : {21, 60, 71, 76, 77, 80, 81, 87, 88, 89, 108}) {
        for (int gap : {0, 3, fall - 1, fall, fall + 1}) {
            p.noteOn(midi, 120);
            play(rate / 200);
            p.noteOn(midi, 0);
            play(gap);
            p.noteOn(midi, 48);
            play(rate / 250);
            p.noteOff(midi);
        }
        p.stopCourse(midi);
    }
    p.control(64, 127);
    for (int i = 0; i < 88; ++i)
        p.noteOn(key(i), 87);
    play(rate / 40);
    for (int i = 0; i < 88; ++i)
        p.noteOff(key(i));
    play(fall + 1);
    p.control(64, 0);
    play(rate / 5);
    return frames;
}
} // namespace

void *operator new(size_t n) { return checked(std::malloc(n ? n : 1), n); }
void *operator new[](size_t n) { return ::operator new(n); }
void *operator new(size_t n, std::align_val_t a) { return checked(_aligned_malloc(n ? n : 1, size_t(a)), n); }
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
    if (argc != 7)
        return 2;
    const std::string_view mode = argv[1];
    const int rate = std::atoi(argv[2]), block = std::atoi(argv[3]), keys = std::atoi(argv[4]);
    const int count = std::atoi(argv[5]);
    if ((mode != "verify" && mode != "measure") || rate < 44100 || rate > 96000 || block < 1 ||
        block > 192 || keys < 1 || keys > 88 || count < 1 || count > 128)
        return 2;
    LARGE_INTEGER hz;
    QueryPerformanceFrequency(&hz);
    std::vector<Trial> trials(mode == "measure" ? count : 0);
    const int hold = holdFrames(rate, block);
    const int span = hold + (travel(rate) / block + 1) * block;
    std::vector<float> audio(2 * (mode == "verify" ? 5 * rate : count * span));
    requests = {};
    piano::Piano model(rate);
    const Requests init = requests;
    requests = {};
    if (mode == "verify")
        audio.resize(2 * verify(model, audio, rate, block));
    else
        measure(model, audio.data(), trials, rate, block, keys);
    if (requests.calls)
        return 3;
    for (float f : audio)
        if (!std::isfinite(f) || std::abs(f) > .991f)
            return 4;
    FILE *out{};
    if (fopen_s(&out, argv[6], "wb") ||
        std::fwrite(audio.data(), sizeof(float), audio.size(), out) != audio.size() || std::fclose(out))
        return 5;
    std::printf("%lld %zu %zu %zu %zu\n", hz.QuadPart, init.calls, init.bytes, init.first, audio.size() / 2);
    for (const auto &t : trials)
        std::printf("%llu %llu %llu %llu %llu %llu\n", t.press.count, t.release.count, t.landing.count,
                    t.press.ticks, t.release.ticks, t.landing.ticks);
}
