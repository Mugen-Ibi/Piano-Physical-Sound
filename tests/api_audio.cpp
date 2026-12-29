// Compare the C dispatch, independent native scheduling and reset paths.
// Track C++ allocation/deallocation in the *statically linked* audio engine.
#include <atelier/atelier.h>
#include <atelier/piano.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <immintrin.h>
#include <new>
#include <vector>
#if defined(_WIN32)
#include <malloc.h>
#endif

namespace {
size_t allocations, releases;
int failIn = -1;
void *allocate(size_t bytes, size_t alignment = 0) {
    if (failIn == 0)
        throw std::bad_alloc();
    if (failIn > 0)
        --failIn;
    void *p = nullptr;
    bytes = std::max(bytes, size_t(1));
    if (!alignment)
        p = std::malloc(bytes);
    else {
#if defined(_WIN32)
        p = _aligned_malloc(bytes, alignment);
#else
        if (posix_memalign(&p, alignment, bytes))
            p = nullptr;
#endif
    }
    if (!p)
        throw std::bad_alloc();
    ++allocations;
    return p;
}
void release(void *p, bool aligned = false) noexcept {
    if (p)
        ++releases;
#if defined(_WIN32)
    if (aligned) {
        _aligned_free(p);
        return;
    }
#else
    (void)aligned;
#endif
    std::free(p);
}
} // namespace

void *operator new(size_t bytes) { return allocate(bytes); }
void *operator new[](size_t bytes) { return allocate(bytes); }
void *operator new(size_t bytes, std::align_val_t a) { return allocate(bytes, size_t(a)); }
void *operator new[](size_t bytes, std::align_val_t a) { return allocate(bytes, size_t(a)); }
void operator delete(void *p) noexcept { release(p); }
void operator delete[](void *p) noexcept { release(p); }
void operator delete(void *p, size_t) noexcept { release(p); }
void operator delete[](void *p, size_t) noexcept { release(p); }
void operator delete(void *p, std::align_val_t) noexcept { release(p, true); }
void operator delete[](void *p, std::align_val_t) noexcept { release(p, true); }
void operator delete(void *p, size_t, std::align_val_t) noexcept { release(p, true); }
void operator delete[](void *p, size_t, std::align_val_t) noexcept { release(p, true); }

namespace {
#define CHECK(c) do { if (!(c)) { std::fprintf(stderr, "api_audio.cpp:%d %s\n", __LINE__, #c); std::abort(); } } while (0)
constexpr atelier_event sequence[] = {
    {0, ATELIER_CONTROL, 64, 58}, {0, ATELIER_NOTE_ON, 21, 110}, {0, ATELIER_NOTE_ON, 108, 72},
    {31, ATELIER_PARAMETER, ATELIER_GAIN, .84f}, {32, ATELIER_NOTE_ON, 61, 76},
    {63, ATELIER_CONTROL, 67, 125}, {64, ATELIER_CONTROL, 66, 127}, {64, ATELIER_NOTE_ON, 84, 2},
    {65, ATELIER_NOTE_OFF, 61, 0}, {418, ATELIER_NOTE_ON, 61, 96},
    {419, ATELIER_PARAMETER, ATELIER_BRIGHTNESS, .7f}, {821, ATELIER_CONTROL, 64, 127},
    {1220, ATELIER_NOTE_ON, 48, 83}, {1500, ATELIER_CONTROL, 123, 0},
    {1801, ATELIER_CONTROL, 121, 0}, {2772, ATELIER_NOTE_ON, 72, 123},
    {3561, ATELIER_NOTE_OFF, 72, 0}, {6001, ATELIER_PARAMETER, ATELIER_ROOM, .1f}
};

void run(const uint32_t rate, const uint32_t backend) {
    if (!atelier_backend_available(backend))
        return;
    piano::Piano direct(int(rate), static_cast<piano::Backend>(backend));
    const atelier_config config{sizeof(config), 1, rate, backend};
    atelier_engine *engine{};
    const size_t initial = allocations;
    CHECK(atelier_create(&config, &engine) == ATELIER_OK);
    CHECK(allocations > initial); // positive control for interception
    const unsigned n = rate / 5;
    std::vector<float> a(n * 2), b(n * 2);
    auto before = allocations, freed = releases;
    piano::HammerTrace trace;
    direct.observeContacts(true);
    unsigned start = 0;
    for (const auto &e : sequence) {
        if (e.offset > start)
            direct.render(a.data() + 2 * start, int(e.offset - start));
        switch (e.type) {
        case ATELIER_NOTE_ON: direct.noteOn(int(e.id), int(e.value)); break;
        case ATELIER_NOTE_OFF: direct.noteOff(int(e.id)); break;
        case ATELIER_CONTROL: direct.control(int(e.id), int(e.value)); break;
        case ATELIER_PARAMETER: {
            auto p = direct.params();
            if (e.id == ATELIER_GAIN)
                p.gain = e.value;
            else if (e.id == ATELIER_BRIGHTNESS)
                p.brightness = e.value;
            else
                p.room = e.value;
            direct.setParams(p);
            break;
        }
        }
        if (e.type == ATELIER_NOTE_ON)
            CHECK(direct.inspectContact(int(e.id), trace) && !trace.count);
        start = e.offset;
    }
    direct.render(a.data() + 2 * start, int(n - start));
    CHECK(direct.inspectContact(21, trace) && trace.complete && trace.count > 0);
    direct.observeContacts(false);
    CHECK(!direct.inspectContact(21, trace));
    direct.observeContacts(true);
    direct.noteOn(21, 80);
    direct.reset();
    CHECK(!direct.inspectContact(21, trace));
    CHECK(allocations == before && releases == freed);
    const unsigned previous = _mm_getcsr();
    for (const unsigned block : {n, 1u, 7u, 32u, 127u, 192u, 1024u}) {
        for (const auto id : {ATELIER_GAIN, ATELIER_BRIGHTNESS, ATELIER_ROOM})
            CHECK(atelier_set_parameter(engine, id, 1) == 0);
        CHECK(atelier_reset(engine) == 0);
        unsigned j = 0;
        for (unsigned pos = 0; pos < n; pos += block) {
            const auto count = std::min(n - pos, block);
            atelier_event events[std::size(sequence)];
            unsigned k = 0;
            while (j < std::size(sequence) && sequence[j].offset < pos + count) {
                events[k] = sequence[j++];
                events[k++].offset -= pos;
            }
            const auto csr = _mm_getcsr();
            CHECK(atelier_process(engine, b.data() + 2 * pos, count, events, k) == 0);
            CHECK(((csr ^ _mm_getcsr()) & 0xffc0u) == 0); // caller rounding and denormal settings
        }
        CHECK(j == std::size(sequence));
        if (std::memcmp(a.data(), b.data(), a.size() * sizeof(float))) {
            auto i = std::mismatch(a.begin(), a.end(), b.begin()).first - a.begin();
            if (size_t(i) < a.size())
                std::fprintf(stderr, "%u backend %u block %u sample %zu, %g vs %g\n",
                             rate, backend, block, size_t(i), a[i], b[i]);
            CHECK(false);
        }
        atelier_state state{};
        state.size = sizeof(state);
        CHECK(atelier_get_state(engine, &state) == 0);
        CHECK(state.events == j && state.frames == n && state.sample_rate == rate);
        CHECK(allocations == before && releases == freed);
    }
    CHECK(atelier_control(engine, 120, 0) == 0);
    CHECK(allocations == before && releases == freed);
    _mm_setcsr(previous);
    // Fault injection on the control thread. The old instrument must survive.
    for (int k : {0, 1, 5}) {
        before = allocations;
        freed = releases;
        failIn = k;
        auto result = atelier_set_sample_rate(engine, rate == 48000 ? 96000 : 48000);
        failIn = -1;
        CHECK(result == ATELIER_OUT_OF_MEMORY);
        CHECK(allocations - before == releases - freed);
        atelier_state state{};
        state.size = sizeof(state);
        CHECK(atelier_get_state(engine, &state) == 0 && state.sample_rate == rate && state.frames == n);
        CHECK(atelier_note_on(engine, 60, 68) == 0);
    }
    CHECK(atelier_process(engine, b.data(), n, nullptr, 0) == 0);
    CHECK(std::any_of(b.begin(), b.end(), [](float v) { return std::abs(v) > .00001f; }));
    atelier_destroy(engine);
    std::printf("%u Hz backend %u, %u frames x 7 partitions bit exact, no new/delete\n", rate, backend, n);
}
} // namespace

int main() {
    for (auto rate : {44100u, 48000u, 88200u, 96000u})
        for (auto backend : {ATELIER_SSE2, ATELIER_AVX2})
            run(rate, backend);
    return 0;
}
