// Offline Windows callback probe. Link to model only. See docs/rd07/performance.md.
#include "atelier/piano.h"
#include "acoustics/radiation.h"
#include "physics/strings.h"
#include <Windows.h>
#include <immintrin.h>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <new>
#include <string>
#include <vector>

namespace {
thread_local size_t allocations;
void *checked(void *p) {
    if (!p)
        throw std::bad_alloc();
    ++allocations;
    return p;
}
using U = unsigned long long;
U cycles() {
    ULONG64 c{};
    if (!QueryThreadCycleTime(GetCurrentThread(), &c))
        std::abort();
    return c;
}
U cpu() {
    FILETIME started, ended, kernel, user;
    if (!GetThreadTimes(GetCurrentThread(), &started, &ended, &kernel, &user))
        std::abort();
    return (U(kernel.dwHighDateTime) << 32) + kernel.dwLowDateTime +
           (U(user.dwHighDateTime) << 32) + user.dwLowDateTime;
}
U qpc() {
    LARGE_INTEGER x;
    QueryPerformanceCounter(&x);
    return x.QuadPart;
}
struct Sample {
    U ticks, count;
};
int note(int i) {
    return 21 + (37 * i) % 88;
}
constexpr int ir[] = {
#include "acoustics/board.inc"
};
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
    if (argc != 7)
        return 2;
    const std::string mode = argv[1];
    const int rate = std::atoi(argv[2]), block = std::atoi(argv[3]), voices = std::atoi(argv[4]);
    const int blocks = std::atoi(argv[5]);
    const bool init = mode == "init", sse = mode == "sse", avx = mode == "avx", plate = mode == "plate";
    const bool moving = mode == "moving", wet = mode == "wet", chord = mode == "chord";
    if ((!init && !sse && !avx && !plate && !wet && !chord && !moving) || rate < 44100 || rate > 96000 ||
        block < 1 || block > 1024 || blocks < 1 || blocks > 1000000 || voices < 0 || voices > 88 ||
        (moving && voices < 4) || ((sse || avx) && block > 64))
        return 2;
    if (avx && !IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        return 77;
    LARGE_INTEGER freq;
    QueryPerformanceFrequency(&freq);
    std::vector<Sample> times(blocks);
    std::unique_ptr<piano::Piano> p;
    std::unique_ptr<piano::physics::Strings> bank;
    std::unique_ptr<piano::Radiation> rad;
    std::vector<float> audio(init ? 0 : size_t(blocks) * block * ((sse || avx) ? 4 : 2));
    if (plate) {
        std::vector<float> matrix(std::size(ir));
        for (size_t i = 0; i < matrix.size(); ++i)
            matrix[i] = ir[i] / 8388608.f;
        rad = std::make_unique<piano::Radiation>(rate, matrix.data(), matrix.size() / 4, 48000);
    } else if (sse || avx)
        bank = avx ? piano::physics::makeAVX(rate) : piano::physics::makeSSE(rate);
    else if (!init)
        p = std::make_unique<piano::Piano>(rate);
    float lift[64]{};
    float *dst = audio.data();
    const unsigned saved = _mm_getcsr();
    if (bank || rad)
        _mm_setcsr(saved | 0x8040u);
    const size_t before = allocations;
    U begin = cpu();
    int event = 0;
    for (int j = 0; j < blocks; ++j) {
        U t = qpc(), c = cycles();
        if (init) {
            p = std::make_unique<piano::Piano>(rate);
        } else if (bank) {
            if (!j)
                for (int i = 0; i < voices; ++i)
                    bank->strike(note(i) - 21, 82, 0, 1);
            bank->block(dst, dst + block, block, lift, dst + 2 * block, dst + 3 * block);
            dst += 4 * block;
        } else if (rad) {
            for (int i = 0; i < block; ++i) {
                int k = j * block + i;
                rad->tick((k % 239 - 119) * .001f, (k % 163 - 81) * .002f, dst[0], dst[1]);
                dst += 2;
            }
        } else {
            if (!j && !moving) {
                if (wet)
                    p->control(64, 127);
                for (int i = 0; i < voices; ++i)
                    p->noteOn(note(i), 82);
            }
            // Exact event times independent of callback size.
            int pos = j * block, end = pos + block;
            while (pos < end) {
                if (moving && pos == event * (rate / 20)) {
                    if (event >= 4)
                        p->noteOff(note((event - 4) % voices));
                    p->control(64, 60 + (event * 7) % 25);
                    p->control(67, (event % 5) * 30);
                    p->control(66, (event % 11) < 3 ? 127 : 0);
                    p->noteOn(note(event % voices), 72 + event % 31);
                    ++event;
                }
                int n = (moving ? std::min(end, event * (rate / 20)) : end) - pos;
                p->render(dst, n);
                pos += n;
                dst += 2 * n;
            }
        }
        U used = cycles() - c;
        times[j] = {qpc() - t, used};
        if (init)
            p.reset(); // Destructor excluded from each timer, included in aggregate CPU time.
    }
    U thread = cpu() - begin;
    size_t delta = allocations - before;
    _mm_setcsr(saved);
    if (delta && !init)
        return 3;
    for (float f : audio)
        if (!std::isfinite(f) || (p && std::abs(f) > .991f))
            return 4;
    FILE *out{};
    if (fopen_s(&out, argv[6], "wb") ||
        (!audio.empty() && std::fwrite(audio.data(), sizeof(float), audio.size(), out) != audio.size()) ||
        std::fclose(out))
        return 5;
    std::printf("%lld %llu %zu\n", freq.QuadPart, thread, delta);
    for (auto [ticks, count] : times)
        std::printf("%llu %llu\n", ticks, count);
}
