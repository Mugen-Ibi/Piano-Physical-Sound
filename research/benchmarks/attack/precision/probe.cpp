#include <atelier/piano.h>
#include <bit>
#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <immintrin.h>
#include <io.h>
#include <vector>

namespace {
unsigned seed, expected;
struct Entry {
    unsigned key, cached, live, compression, force;
};
std::vector<Entry> trace;
unsigned bits(float x) {
    const auto u = std::bit_cast<unsigned>(x);
    if ((u & 0x7f800000) == 0x7f800000)
        std::abort();
    return u;
}
void emit(const void *data, size_t bytes) {
    if (std::fwrite(data, 1, bytes, stdout) != bytes)
        std::abort();
}
} // namespace

float fpSeed(int key) {
    return std::bit_cast<float>(key == 21 ? seed : 0u);
}
void fpObserve(int key, float cached, float live, float compression, float force, unsigned csr) {
    if ((csr & 0xffc0u) != expected)
        std::abort();
    trace.push_back({unsigned(key), bits(cached), bits(live), bits(compression), bits(force)});
}

static void run(piano::Backend backend, unsigned flags, unsigned rounding, int mode, unsigned injected) {
    _mm_setcsr(0x1f80);
    piano::Piano piano(96000, backend);
    if (piano.diagnostics().backend != backend)
        std::abort();
    const unsigned start = 0x1f80 | flags | (rounding << 13);
    const unsigned other = 0x1f80 | flags | (((rounding + 1) % 4) << 13);
    const unsigned initial = mode == 1 ? other : start;
    _mm_setcsr(start);
    auto render = [&](int n, unsigned env) {
        float output[2 * 256]{};
        trace.clear();
        expected = env | 0x8040;
        _mm_setcsr(env);
        piano.render(output, n);
        if (_mm_getcsr() != env || trace.empty())
            std::abort();
        unsigned header[]{unsigned(trace.size()), unsigned(n)};
        emit(header, sizeof(header));
        emit(trace.data(), sizeof(Entry) * trace.size());
        for (int i = 0; i < 2 * n; ++i)
            bits(output[i]);
        emit(output, 2 * n * sizeof(float));
        _mm_setcsr(start);
    };
    auto play = [&](int velocity) {
        for (int key : {21, 40, 64, 108})
            piano.noteOn(key, velocity);
    };
    seed = injected;
    play(112);
    seed = 0;
    render(193, initial);
    piano.control(64, 127);
    piano.control(66, 127);
    piano.noteOff(64);
    play(37);
    piano.control(67, 110);
    play(127);
    render(1, initial);
    render(31, mode == 2 ? other : initial);
    render(65, initial);
    piano.control(67, 0);
    piano.control(66, 0);
    piano.control(64, 0);
    play(55);
    render(97, initial);
    for (int key : {21, 40, 64, 108})
        piano.stopCourse(key);
    play(90);
    render(7, initial);
    piano.reset();
    play(73);
    render(17, initial);
    _mm_setcsr(0x1f80);
    piano.setSampleRate(48000);
    _mm_setcsr(start);
    play(100);
    render(64, initial);
}

int main() {
    if (_setmode(_fileno(stdout), _O_BINARY) == -1)
        return 2;
    const unsigned saved = _mm_getcsr();
    for (auto backend : {piano::Backend::SSE2, piano::Backend::AVX2})
        for (unsigned flags : {0u, 0x40u, 0x8000u, 0x8040u})
            for (unsigned r = 0; r < 4; ++r)
                for (int mode = 0; mode < 3; ++mode)
                    for (unsigned x : {0u, 0x007fffffu, 0x01800000u})
                        run(backend, flags, r, mode, x);
    _mm_setcsr(saved);
}
