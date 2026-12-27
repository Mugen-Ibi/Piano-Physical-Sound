// A10k: include the unchanged implementation to see the complete Model.
#include "piano.cpp"
#include <bit>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <limits>

using namespace piano;
using namespace piano::physics;
using Word = std::uint32_t;
static_assert(std::endian::native == std::endian::little && sizeof(float) == 4);
static_assert(std::numeric_limits<float>::is_iec559 && BridgeField::frames == 64);

// Explicit instantiation permits naming the private member (C++ [temp.spec]).
// Only expose the bank for reading. No offset assumptions or class edits.
struct View {
    friend const Receivers &inspect(const Piano &, View);
};
template <auto member> struct Access {
    friend const Receivers &inspect(const Piano &p, View) { return (p.*member)->receivers; }
};
template struct Access<&Piano::m>;

template <class Bank> static Word phase(const Bank &b) {
    if constexpr (requires { b.phase; })
        return b.phase;
    else
        return 64;
}

template <class Mode> static Word rest(const Mode &a, const Mode &b) {
    if constexpr (requires { Mode::atRest(a, b); })
        return Mode::atRest(a, b);
    else
        return 2;
}

// Preserve bit patterns even in DAZ mode. Last two words are predicate
// results for the MIDI 88 upper group and the whole MIDI 88 course.
static void save(std::ostream &out, const Receivers &b) {
    std::array<Word, 88 * 16 + 88 + 6> row{};
    size_t i = 0;
    auto put = [&](float x) { row.at(i++) = std::bit_cast<Word>(x); };
    for (const auto &key : b.sympathetic)
        for (const auto &group : key)
            for (int lane = 0; lane < 4; ++lane) {
                put(simd::get(group.x, lane));
                put(simd::get(group.v, lane));
            }
    for (const auto &key : b.receiver)
        put(key.remaining);
    put(b.load.bass);
    put(b.load.first);
    put(b.load.second);
    row.at(i++) = phase(b);
    const auto &key = b.sympathetic[88 - 21];
    row.at(i++) = key[1].silent();
    row.at(i++) = rest(key[0], key[1]);
    out.write(reinterpret_cast<const char *>(row.data()), sizeof(Word) * i);
}

static void coefficients(std::ostream &out, const Receivers &b) {
    for (const auto &key : b.sympathetic)
        for (const auto &group : key)
            for (int lane = 0; lane < 4; ++lane) {
                const float values[]{simd::get(group.c, lane), simd::get(group.s, lane),
                                     simd::get(group.drive, lane)};
                out.write(reinterpret_cast<const char *>(values), sizeof values);
            }
}

static void render(std::ostream &out, Piano &p, int n, int pedal, int releasedKey) {
    float discard[2 * 1024]{};
    p.reset();
    p.control(64, pedal);
    p.render(discard, n);
    if (releasedKey) {
        if (!(p.diagnostics().rail > .12f))
            throw std::runtime_error("Expected raised rail");
        p.control(64, 0);
        for (int i = 0; i < 8; ++i)
            p.render(discard, 1024);
        if (p.diagnostics().rail != 0)
            throw std::runtime_error("Expected closed rail");
    }
    save(out, inspect(p, View{}));
    p.noteOn(releasedKey ? releasedKey : 60, 90);
    for (int length : {1, 8, 64}) {
        p.render(discard, length);
        save(out, inspect(p, View{}));
    }
}

// As in A10f isolate.cpp, operate on the receiver bank without the hammer.
static void inject(std::ostream &out, Receivers &b, bool wide, int n, int cut, int axis, Word bits) {
    std::array<Damper, 88> dampers{};
    for (int k = firstUndamped; k <= 108; ++k)
        dampers[k - 21].alwaysOpen = true;
    auto step = [&](int frames, int start) {
        BridgeField bridge{};
        float lift[64]{}, sym[64]{}, bass[64]{};
        std::fill(lift + start, lift + frames, .5f);
        b.block(bridge, dampers, lift, frames, start < frames, wide, sym, bass);
    };
    b.reset();
    if (n)
        step(n, n);
    auto &g = b.sympathetic[88 - 21][1];
    simd::set(axis ? g.v : g.x, 3, std::bit_cast<float>(bits));
    save(out, b);
    step(64, cut);
    save(out, b);
}

int main(int argc, char **argv) {
    if (argc != 3 || !platform::avx2())
        return 2;
    std::ofstream out(argv[1], std::ios::binary);
    std::ofstream coeff(argv[2], std::ios::binary);
    if (!out || !coeff)
        return 3;
    int rate, width, n, pedal, axis, flush;
    Word bits;
    const unsigned normal = _mm_getcsr() & ~(0x8040u | 0x6000u);
    std::unique_ptr<Piano> piano;
    std::unique_ptr<Receivers> bank;
    int prior = 0, backend = 0;
    while (std::cin >> rate >> width >> n >> pedal >> axis >> bits >> flush) {
        if (rate < 44100 || rate > 96000 || width < 1 || width > 2 || n < 0 || n > 1024
            || pedal < 0 || pedal > (axis < 0 ? 127 : 64) || axis < -2 || axis > 1
            || (axis == -2 && (bits < 21 || bits > 108))
            || (bits & 0x7fffffffu) >= 0x800000u || flush < 0 || flush > 1)
            return 4;
        _mm_setcsr(normal);
        if (rate != prior || width != backend) {
            piano = std::make_unique<Piano>(rate, width == 1 ? Backend::SSE2 : Backend::AVX2);
            coefficients(coeff, inspect(*piano, View{}));
            bank = std::make_unique<Receivers>(rate, 1.f / rate);
            prior = rate;
            backend = width;
        }
        if (axis < 0)
            render(out, *piano, n, pedal, axis == -2 ? static_cast<int>(bits) : 0);
        else {
            _mm_setcsr(normal | (flush ? 0x8040u : 0u));
            inject(out, *bank, width == 2, n, pedal, axis, bits);
        }
    }
    out.close();
    coeff.close();
    return out && coeff && std::cin.eof() ? 0 : 5;
}
