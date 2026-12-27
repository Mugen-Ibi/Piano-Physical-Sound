// R45e. Build only against a checked R45a force tap, outside the product.
#include "force.cpp"
#include <algorithm>
#include <array>
#include <cstddef>
#include <fstream>
#include <stdexcept>

namespace piano::physics {
namespace {
constexpr int rate = 48000;
constexpr int steps[] = {1200, 9600, 19200, 28800};

class File {
    std::ofstream file;

  public:
    File() {
        file.exceptions(std::ios::failbit | std::ios::badbit);
        file.open("states.f32", std::ios::binary);
    }
    void put(float value) {
        if (!std::isfinite(value))
            throw std::runtime_error("non-finite mode");
        file.write(reinterpret_cast<const char *>(&value), sizeof value);
    }
    void close() { file.close(); }
};

void coefficients(File &out, const Key &key, int n, float frequency) {
    const auto &z = key.g[(n - 1) / lanes];
    const int i = (n - 1) % lanes;
    out.put(frequency);
    for (const auto &v : {z.impulse, z.commonLoss, z.basePickup, z.baseHPickup, z.pickup, z.hPickup})
        out.put(simd::get(v, i));
    for (int j = 0; j < 3; ++j) {
        out.put(j < key.strings ? simd::get(z.c[j], i) : 0);
        out.put(j < key.strings ? simd::get(z.s[j], i) : 0);
    }
    out.put(simd::get(z.hc, i));
    out.put(simd::get(z.hs, i));
}

void state(File &out, const Key &key, int n) {
    const auto &z = key.g[(n - 1) / lanes];
    const int i = (n - 1) % lanes;
    for (int j = 0; j < 3; ++j) {
        out.put(j < key.strings ? simd::get(z.x[j], i) : 0);
        out.put(j < key.strings ? simd::get(z.v[j], i) : 0);
    }
    out.put(simd::get(z.hx, i));
    out.put(simd::get(z.hv, i));
}

void strike(File &out, Bank &bank, int midi, int velocity) {
    bank.reset();
    const auto &key = bank.keys[midi - 21];
    const float speed = bank.strike(midi - 21, float(velocity), 0.f, 1.f);
    if (key.tracking || key.extraLoss != 0 || key.contact > steps[0])
        throw std::runtime_error("initial condition");
    for (int j = 0; j < key.strings; ++j)
        if (key.contactWeight[j] != 1)
            throw std::runtime_error("unequal wire loading");
    const auto scale = scaleAt(midi);
    int count = 0;
    while (count < 96 && partial(scale.f, scale.b, count + 1) <= 16000.f)
        ++count;
    if ((count + lanes - 1) / lanes != key.count)
        throw std::runtime_error("group count");
    for (float x : {float(midi), float(velocity), speed, float(key.strings), float(count)})
        out.put(x);
    for (int n = 1; n <= count; ++n)
        coefficients(out, key, n, partial(scale.f, scale.b, n));
    const unsigned csr = _mm_getcsr();
    _mm_setcsr(csr | 0x8040u);
    int elapsed = 0;
    for (int stop : steps) {
        while (elapsed < stop) {
            const int size = std::min(stop - elapsed, BridgeField::frames);
            BridgeField::Buffer l{}, r{}, lift{}, b{}, t{};
            bank.block(l.data(), r.data(), size, lift.data(), b.data(), t.data());
            for (int i = 0; i < size; ++i) {
                if (elapsed + i < steps[0])
                    out.put(force45[i]);
                else if (force45[i] != 0)
                    throw std::runtime_error("late force");
            }
            if (!key.life || key.extraLoss != 0 || key.pedalLoss != 0 || key.slideLoss != 0 || key.tracking)
                throw std::runtime_error("not in constant coefficient motion");
            elapsed += size;
        }
        if (key.contact)
            throw std::runtime_error("unexpected contact after 25 ms");
        for (int n = 1; n <= count; ++n)
            state(out, key, n);
    }
    _mm_setcsr(csr);
}
} // namespace
} // namespace piano::physics

int main() {
    using namespace piano::physics;
    static_assert(sizeof(float) == 4 && lanes == 8);
    auto bank = std::make_unique<Bank>(rate);
    File out;
    for (int midi = 21; midi <= 68; ++midi)
        for (int velocity : {12, 111})
            strike(out, *bank, midi, velocity);
    out.close();
}
