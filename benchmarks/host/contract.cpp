// Exercise an uninstrumented shared library through ABI 1. The binary stream
// contains the input, host FP settings, observable state and raw stereo bits.
#include <atelier/atelier.h>
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <immintrin.h>
#include <vector>

#ifdef _WIN32
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <fcntl.h>
#include <io.h>
using Char = wchar_t;
#else
#include <dlfcn.h>
using Char = char;
#endif

namespace {
using U = std::uint32_t;
using List = std::vector<atelier_event>;
static_assert(sizeof(atelier_event) == 16 && sizeof(atelier_state) == 56);
static_assert(std::endian::native == std::endian::little);

void require(bool condition, const char *why) {
    if (!condition) {
        std::fprintf(stderr, "Atelier host check failed (%s)\n", why);
        std::exit(2);
    }
}

void write(const void *data, size_t size) {
    if (size != 0)
        require(std::fwrite(data, 1, size, stdout) == size, "short write");
}

struct Library {
#ifdef _WIN32
    HMODULE module;
    explicit Library(const Char *path) : module(LoadLibraryW(path)) {}
#else
    void *module;
    explicit Library(const Char *path) : module(dlopen(path, RTLD_NOW | RTLD_LOCAL)) {}
#endif
    template <class T> T get(const char *name) {
        require(module != nullptr, "load library");
#ifdef _WIN32
        auto address = GetProcAddress(module, name);
#else
        auto address = dlsym(module, name);
#endif
        require(address != nullptr, name);
        return std::bit_cast<T>(address);
    }
    // One absolute library path per process. No link-time engine dependency.
#define ATELIER_SYMBOL(name) decltype(&atelier_##name) name = get<decltype(&atelier_##name)>("atelier_" #name)
    ATELIER_SYMBOL(abi_version);
    ATELIER_SYMBOL(create);
    ATELIER_SYMBOL(destroy);
    ATELIER_SYMBOL(process);
    ATELIER_SYMBOL(control);
    ATELIER_SYMBOL(note_on);
    ATELIER_SYMBOL(note_off);
    ATELIER_SYMBOL(set_sample_rate);
    ATELIER_SYMBOL(reset);
    ATELIER_SYMBOL(get_state);
#undef ATELIER_SYMBOL
};

constexpr U nearest = 0x1f80;
constexpr U env(U i) {
    return nearest | ((i & 3u) << 13) | ((i & 4u) ? 0x40u : 0u) | ((i & 8u) ? 0x8000u : 0u);
}
void ok(atelier_status rc) {
    require(rc == ATELIER_OK, "ABI status");
}

class Instance {
    const Library &api;
    atelier_engine *engine{};
    U id, width, hz, phase{};
    std::uint64_t frames{}, events{};
    List pending;
    std::array<float, 2048> pcm;
    U caller = nearest;

    void verifyHost() const {
        require((_mm_getcsr() & 0xffc0u) == caller, "MXCSR control bits");
    }
  public:
    Instance(const Library &library, U index, U backend, U rate)
        : api(library), id(index), width(backend), hz(rate) {
        host(nearest);
        const atelier_config cfg{sizeof(cfg), ATELIER_ABI_VERSION, rate, backend};
        ok(api.create(&cfg, &engine));
        require(engine != nullptr, "create");
        verifyHost();
    }
    ~Instance() {
        host(nearest);
        api.destroy(engine);
    }
    Instance(const Instance &) = delete;
    Instance &operator=(const Instance &) = delete;
    void host(U value) {
        caller = value;
        _mm_setcsr(value);
    }
    void reset(U replacement = 0) {
        require(pending.empty(), "unused immediate input");
        if (replacement) {
            hz = replacement;
            ok(api.set_sample_rate(engine, hz));
        } else {
            ok(api.reset(engine));
        }
        frames = events = 0;
        verifyHost();
    }
    void on(U key, U v) {
        ok(api.note_on(engine, key, v));
        verifyHost();
        pending.push_back({0, ATELIER_NOTE_ON, key, float(v)});
    }
    void off(U key) {
        ok(api.note_off(engine, key));
        verifyHost();
        pending.push_back({0, ATELIER_NOTE_OFF, key, 0});
    }
    void cc(U number, U v) {
        ok(api.control(engine, number, v));
        verifyHost();
        pending.push_back({0, ATELIER_CONTROL, number, float(v)});
    }
    void render(U n, U settings, const List &scheduled = {}) {
        require(n && 2 * n <= pcm.size(), "test buffer size");
        std::fill_n(pcm.data(), 2 * n, std::bit_cast<float>(0x7fc00001u));
        host(settings);
        ok(api.process(engine, pcm.data(), n, scheduled.data(), U(scheduled.size())));
        verifyHost();
        atelier_state s{};
        s.size = sizeof(s);
        ok(api.get_state(engine, &s));
        verifyHost();
        frames += n;
        events += scheduled.size() + pending.size();
        require(s.backend == width && s.sample_rate == hz && s.frames == frames && s.events == events &&
                s.size == sizeof(s) && !s.reserved, "state");
        for (U i = 0; i < 2 * n; ++i)
            require((std::bit_cast<U>(pcm[i]) & 0x7f800000u) != 0x7f800000u, "nonfinite audio");
        const U header[]{id, phase++, settings, n, U(pending.size()), U(scheduled.size())};
        write(header, sizeof(header));
        write(pending.data(), sizeof(atelier_event) * pending.size());
        write(scheduled.data(), sizeof(atelier_event) * scheduled.size());
        write(&s, sizeof(s));
        write(pcm.data(), 2 * n * sizeof(float));
        pending.clear();
    }
};

void transitions(const Library &api, U id, U backend, U from, U to, bool split) {
    Instance piano(api, id, backend, 96000);
    const U initial = split ? from : to;
    auto strike = [&](U velocity) {
        for (U key : {21u, 40u, 64u, 108u})
            piano.on(key, velocity);
    };
    piano.host(from);
    strike(112);
    piano.render(193, initial);
    piano.host(from);
    piano.cc(64, 127);
    piano.cc(66, 127);
    piano.off(64);
    strike(37);
    piano.cc(67, 110);
    strike(127);
    piano.render(1, initial);
    piano.render(31, to);
    piano.render(65, initial);
    piano.host(from);
    for (U pedal : {67u, 66u, 64u})
        piano.cc(pedal, 0);
    strike(55);
    piano.render(97, initial);
    piano.host(from);
    piano.cc(120, 0);
    strike(90);
    piano.render(7, initial);
    piano.host(from);
    piano.reset();
    strike(73);
    piano.render(17, initial);
    piano.host(nearest);
    piano.reset(48000);
    piano.host(from);
    strike(100);
    piano.render(64, initial);
}

// A silent start, then mechanical drive, a first blow and a new silent
// interval after a scheduled all-sound-off. Exercise a last-frame note too.
void prelude(const Library &api, U id, U backend, U from, U to) {
    Instance piano(api, id, backend, 96000);
    piano.render(65, from);
    piano.render(193, from, {{0, ATELIER_CONTROL, 64, 127}, {47, ATELIER_NOTE_ON, 21, 0},
                            {64, ATELIER_CONTROL, 66, 127}, {65, ATELIER_PARAMETER, ATELIER_ROOM, 0}});
    piano.render(97, to, {{0, ATELIER_CONTROL, 67, 110}, {17, ATELIER_NOTE_ON, 40, 112},
                         {17, ATELIER_NOTE_ON, 104, 1}, {51, ATELIER_NOTE_OFF, 40, 0}});
    piano.render(129, to);
    piano.render(64, from, {{13, ATELIER_CONTROL, 120, 0}, {14, ATELIER_CONTROL, 67, 81}});
    piano.render(257, to, {{0, ATELIER_CONTROL, 64, 48}, {117, ATELIER_CONTROL, 121, 0},
                          {256, ATELIER_NOTE_ON, 60, 32}});
    piano.render(127, from);
    piano.reset();
    piano.render(97, to, {{33, ATELIER_NOTE_OFF, 108, 0}, {63, ATELIER_CONTROL, 64, 127}});
}

List crowded(U count) {
    List timeline;
    auto group = [&](U at, U v, bool spread = false) {
        for (U i = 0; i < count; ++i) {
            const U key = 21 + (39 + 35 * i) % 88;
            timeline.push_back({at + (spread ? i : 0), U(v ? ATELIER_NOTE_ON : ATELIER_NOTE_OFF), key, float(v)});
        }
    };
    timeline.push_back({0, ATELIER_PARAMETER, ATELIER_DYNAMICS, .6f});
    group(0, 12);
    timeline.push_back({31, ATELIER_CONTROL, 64, 64});
    group(63, 0);
    timeline.push_back({64, ATELIER_CONTROL, 66, 127});
    timeline.push_back({64, ATELIER_CONTROL, 67, 110});
    group(64, 127);
    timeline.push_back({191, ATELIER_PARAMETER, ATELIER_BRIGHTNESS, 1.5f});
    timeline.push_back({192, ATELIER_CONTROL, 67, 0});
    group(192, 1, true);
    timeline.push_back({383, ATELIER_CONTROL, 64, 127});
    group(384, 0);
    timeline.push_back({511, ATELIER_PARAMETER, ATELIER_DYNAMICS, 1.4f});
    group(512, 76);
    timeline.push_back({1023, ATELIER_CONTROL, 66, 0});
    group(1023, 111);
    group(1024, 0);
    timeline.push_back({1537, ATELIER_CONTROL, 64, 0});
    group(2047, 42, true);
    timeline.push_back({3071, ATELIER_CONTROL, 123, 0});
    timeline.push_back({4096, ATELIER_CONTROL, 121, 0});
    return timeline;
}

void chord(const Library &api, U id, U backend, U rate, U block, U count) {
    constexpr U length = 4097;
    Instance piano(api, id, backend, rate);
    const auto timeline = crowded(count);
    auto event = timeline.begin();
    for (U start = 0; start < length; start += block) {
        const U n = std::min(block, length - start);
        List scheduled;
        while (event != timeline.end() && event->offset < start + n) {
            require(event->offset >= start, "event order");
            scheduled.push_back(*event++);
            scheduled.back().offset -= start;
        }
        piano.render(n, nearest, scheduled);
    }
    require(event == timeline.end(), "missing event");
}

void decay(const Library &api, U id, U backend, U rate) {
    Instance piano(api, id, backend, rate);
    piano.cc(64, 127);
    for (U v = 1; v <= 127; ++v) {
        piano.cc(67, (v * 13) % 128);
        for (U key = 21; key <= 108; ++key)
            piano.on(key, v);
        piano.render(257, nearest);
    }
    for (U key = 21; key <= 108; ++key)
        piano.off(key);
    for (U sustain : {127u, 64u, 0u}) {
        piano.cc(64, sustain);
        for (U i = 0; i < rate; i += 512)
            piano.render(std::min(512u, rate - i), nearest);
    }
}
} // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
    require(_setmode(_fileno(stdout), _O_BINARY) != -1, "binary output");
#else
int main(int argc, char **argv) {
#endif
    require(argc == 3, "library and test index required");
    const U saved = _mm_getcsr();
    Library api(argv[1]);
    require(api.abi_version() == ATELIER_ABI_VERSION, "wrong ABI version");
    const int suite = argv[2][0] - '0';
    require(suite >= 1 && suite <= 4 && !argv[2][1], "unknown test");
    U index = 0;
    for (U backend : {ATELIER_SSE2, ATELIER_AVX2}) {
        if (suite == 1) {
            for (U from = 0; from < 16; ++from)
                for (U to = 0; to < 16; ++to)
                    for (bool split : {false, true})
                        transitions(api, index++, backend, env(from), env(to), split);
        } else if (suite == 4) {
            for (U from = 0; from < 16; ++from)
                for (U to = 0; to < 16; ++to)
                    prelude(api, index++, backend, env(from), env(to));
        } else {
            for (U rate : {44100u, 48000u, 88200u, 96000u}) {
                if (suite == 2) {
                    for (U block : {32u, 64u, 128u, 192u, 256u, 512u, 1024u})
                        for (U voices : {1u, 8u, 16u, 32u, 64u, 88u})
                            chord(api, index++, backend, rate, block, voices);
                } else {
                    decay(api, index++, backend, rate);
                }
            }
        }
    }
    _mm_setcsr(saved);
    require(std::fflush(stdout) == 0, "flush");
}
