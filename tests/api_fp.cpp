// MIDI is integer-valued even in a host that treats denormal operands as zero.
#include "atelier/atelier.h"
#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <immintrin.h>

namespace {
unsigned failures;
void check(bool pass, int line, unsigned bits) {
    if (pass)
        return;
    if (++failures < 10)
        std::fprintf(stderr, "api_fp line %d bits=%08x MXCSR=%08x\n", line, bits, _mm_getcsr());
}
#define VERIFY(cond) check((cond), __LINE__, bits)

atelier_state read(atelier_engine *engine) {
    atelier_state state{};
    state.size = sizeof(state);
    if (atelier_get_state(engine, &state) != ATELIER_OK)
        std::abort();
    return state;
}

void run(unsigned backend, unsigned setting) {
    if (!atelier_backend_available(backend))
        return;
    const auto saved = _mm_getcsr();
    _mm_setcsr((saved & ~0x8040u) | setting);
    const atelier_config config{sizeof(config), ATELIER_ABI_VERSION, 48000, backend};
    atelier_engine *engine{};
    if (atelier_create(&config, &engine) || atelier_note_on(engine, 60, 100))
        std::abort();
    const auto held = read(engine);
    std::array<float, 64> buffer;
    buffer.fill(-8.f);
    const auto original = buffer;
    for (const unsigned bits : {1u, 0x007fffffu, 0x00800000u, 0x80000001u, 0x807fffffu, 0x80800000u,
                                0x7f800000u, 0xff800000u, 0x7fc00001u, 0x7fa00001u, 0x3f000000u}) {
        const float value = std::bit_cast<float>(bits);
        for (unsigned kind : {ATELIER_NOTE_ON, ATELIER_NOTE_OFF, ATELIER_CONTROL}) {
            const atelier_event input[] = {{0, ATELIER_NOTE_ON, 62, 117},
                {16, kind, kind == ATELIER_CONTROL ? 64u : 60u, value}};
            VERIFY(atelier_process(engine, buffer.data(), 32, input, 2) == ATELIER_INVALID_EVENT);
            const auto state = read(engine);
            VERIFY(std::memcmp(&held, &state, sizeof(state)) == 0);
            VERIFY(buffer == original);
        }
        if (bits & 0x80000000u || bits > 0x7f7fffffu) {
            const atelier_event e{3, ATELIER_PARAMETER, ATELIER_GAIN, value};
            VERIFY(atelier_process(engine, buffer.data(), 32, &e, 1) == ATELIER_INVALID_PARAMETER);
            VERIFY(atelier_set_parameter(engine, ATELIER_GAIN, value) == ATELIER_INVALID_PARAMETER);
            const auto state = read(engine);
            VERIFY(std::memcmp(&held, &state, sizeof(state)) == 0);
            VERIFY(buffer == original);
        }
    }
    // A nonnegative continuous target can be subnormal. The target query
    // must return its bits regardless of arithmetic flush mode.
    for (const unsigned bits : {1u, 0x007fffffu, 0x00800000u, 0x3f800000u}) {
        const float value = std::bit_cast<float>(bits);
        VERIFY(atelier_set_parameter(engine, ATELIER_GAIN, value) == ATELIER_OK);
        float target{};
        VERIFY(atelier_get_parameter(engine, ATELIER_GAIN, &target) == ATELIER_OK);
        VERIFY(std::bit_cast<unsigned>(target) == bits);
        if (bits < 0x00800000u)
            VERIFY(atelier_set_parameter(engine, ATELIER_BRIGHTNESS, value) == ATELIER_INVALID_PARAMETER);
    }
    for (const unsigned bits : {0u, 0x80000000u}) {
        const float zero = std::bit_cast<float>(bits);
        const atelier_event e[] = {{0, ATELIER_NOTE_ON, 60, 96}, {2, ATELIER_NOTE_ON, 60, zero},
                                   {3, ATELIER_CONTROL, 64, zero}, {4, ATELIER_NOTE_OFF, 60, zero}};
        VERIFY(atelier_process(engine, buffer.data(), 32, e, 4) == ATELIER_OK);
        VERIFY(read(engine).held_keys == 0);
        VERIFY((_mm_getcsr() & 0x8040u) == setting);
    }
    atelier_destroy(engine);
    _mm_setcsr(saved);
}
} // namespace

int main() {
    for (auto backend : {ATELIER_SSE2, ATELIER_AVX2})
        for (unsigned setting : {0u, 0x8000u, 0x40u, 0x8040u})
            run(backend, setting);
    if (failures)
        std::fprintf(stderr, "%u failures\n", failures);
    return failures ? 1 : 0;
}
