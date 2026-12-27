// A10f: inject one displacement, bypassing the hammer, board, room and output.
#include "physics/receivers.h"
#include "platform/cpu.h"
#include <array>
#include <bit>
#include <cmath>
#include <fstream>
#include <iostream>
#include <limits>

using namespace piano;
using namespace piano::physics;
static constexpr int length = BridgeField::frames;
static_assert(length == 64 && std::endian::native == std::endian::little);
static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);

struct Input {
    int rate, width, key, phase, cut;
    float x;
};
using Row = std::array<float, length * 2 + 2>;

enum class Trial { closed, full, split };

static Row observe(Receivers &bank, const Input &p, Trial trial) {
    Row row{};
    std::array<Damper, 88> dampers{};
    for (int i = firstUndamped; i <= 108; ++i)
        dampers[i - 21].alwaysOpen = true;

    auto run = [&](int offset, int n, int start) {
        BridgeField bridge{};
        float lift[length]{}, sym[length]{}, bass[length]{};
        for (int i = 0; i < n; ++i)
            lift[i] = i >= start ? .5f : 0.f;
        bank.block(bridge, dampers, lift, n, start < n, p.width == 2, sym, bass);
        for (int i = 0; i < n; ++i) {
            row[2 * (offset + i)] = sym[i];
            row[2 * (offset + i) + 1] = bass[i];
        }
    };

    bank.reset();
    if (p.phase != 0)
        run(0, p.phase, p.phase);
    auto &mode = bank.sympathetic[p.key - 21][0];
    simd::set(mode.x, 0, p.x);
    if (trial == Trial::split) {
        run(0, p.cut, p.cut);
        run(p.cut, length - p.cut, 0);
    } else {
        run(0, length, trial == Trial::full ? p.cut : length);
    }
    row[2 * length] = simd::get(mode.x, 0);
    row[2 * length + 1] = simd::get(mode.v, 0);
    return row;
}

int main(int argc, char **argv) {
    if (argc != 2 || !platform::avx2())
        return 2;
    std::ofstream stream(argv[1], std::ios::binary);
    if (!stream)
        return 3;
    _mm_setcsr(_mm_getcsr() | 0x8040u);
    Receivers low(44100, 1.f / 44100), high(96000, 1.f / 96000);
    Input p{};
    while (std::cin >> p.rate >> p.width >> p.key >> p.phase >> p.cut >> p.x) {
        if ((p.rate != 44100 && p.rate != 96000) || (p.width != 1 && p.width != 2)
            || p.key < 21 || p.key > 108 || p.phase < 0 || p.phase >= length || p.cut < 1
            || p.cut >= length || !std::isfinite(p.x))
            return 4;
        auto &bank = p.rate == 44100 ? low : high;
        for (auto trial : {Trial::closed, Trial::full, Trial::split}) {
            const auto row = observe(bank, p, trial);
            for (float value : row)
                if (!std::isfinite(value))
                    return 5;
            stream.write(reinterpret_cast<const char *>(row.data()), sizeof(float) * row.size());
        }
    }
    stream.close();
    return stream && std::cin.eof() ? 0 : 6;
}
