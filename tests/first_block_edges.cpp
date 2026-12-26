// R31 edge cases. Synthetic key, pedal, action and reset events.
// Exercise a recorded direct target beside the normal (unmodified) model.
#include "piano.h"
#include "strings.h"
#include <Windows.h>
#include <immintrin.h>
#include <array>
#include <cstdio>
#include <cstdlib>
#include <vector>

namespace {
struct Event {
    float prediction, force;
    int midi, iterations;
};
static_assert(sizeof(Event) == 16);
std::vector<Event> tape;
size_t cursor{};
} // namespace

#define makeSSE makeRecordedSSE
#define makeAVX makeRecordedAVX
#include "first_strings.cpp"
#undef makeSSE
#undef makeAVX

int main(int argc, char **argv) {
    using namespace piano::physics;
    if (argc != 5)
        return 1;
    const int hz = std::atoi(argv[1]), partition = std::atoi(argv[2]);
    if ((hz != 44100 && hz != 48000 && hz != 96000) || partition < 0 || partition > 5)
        return 2;
    if (!IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE))
        return 77;
    constexpr int keys[]{21, 22, 30, 35, 42, 47, 52, 60, 64, 68, 69, 79, 87, 88, 89, 97, 105, 108};
    constexpr int length = 11008;
    constexpr int patterns[]{1, 7, 8, 13, 32, 63, 64, 65, 96, 192};
    constexpr int regular[]{1, 32, 64, 192, 37};
    constexpr size_t numKeys = std::size(keys);
    const float dt = 1.f / hz;
    auto bank = std::make_unique<Bank>(hz);
    piano::Piano piano(hz);
    std::vector<float> signal(length * 8);
    tape.resize(length * numKeys);
    unsigned saved = _mm_getcsr();
    _mm_setcsr(saved | 0x8040u);
    float pedal{}, soft{}, sost{}, railDepth{}, railSpeed{};
    int pos{}, index{};
    auto cc = [&](int id, int value) {
        piano.control(id, value);
        const float u = unit(value / 127.f);
        if (id == 64)
            pedal = u;
        if (id == 67)
            soft = u;
        if (id == 66) {
            if ((u >= .5f) != (sost >= .5f))
                for (auto &key : bank->dampers)
                    key.latched = u >= .5f && key.held;
            sost = u;
        }
    };
    auto press = [&](int v) {
        for (int k : keys) {
            piano.noteOn(k, v);
            if (v)
                bank->strike(k - 21, float(v), soft, 1);
            else
                bank->dampers[k - 21].held = false;
        }
    };
    auto until = [&](int target) {
        while (pos < target) {
            int n = partition == 5 ? patterns[index++ % std::size(patterns)] : regular[partition];
            n = std::min(n, target - pos);
            piano.render(signal.data() + 2 * pos, n);
            while (n > 0) {
                int m = std::min(n, BridgeField::frames);
                BridgeField::Buffer lift{};
                for (int i = 0; i < m; ++i) {
                    const float w = pedal > railDepth ? 310.f : 245.f;
                    railSpeed += dt * w * (w * (pedal - railDepth) - 2 * railSpeed);
                    railDepth = unit(railDepth + dt * railSpeed);
                    if (std::abs(pedal - railDepth) < .00004f && std::abs(railSpeed) < .02f) {
                        railDepth = pedal;
                        railSpeed = 0;
                    }
                    lift[i] = ease((railDepth - .12f) / .68f);
                }
                float *l = signal.data() + 2 * length + pos;
                bank->block(l, l + length, m, lift.data(), l + 2 * length, l + 3 * length);
                std::copy_n(bank->bridge.contact.data(), m, l + 4 * length);
                std::copy_n(bank->bridge.upper.data(), m, l + 5 * length);
                pos += m;
                n -= m;
            }
        }
    };
    // Rail without blows, simultaneous events, weak restrikes while the
    // rail is moving, latch crossing and both sides of the shift threshold.
    cc(64, 127);
    cc(66, 127);
    press(0);
    until(193);
    if (cursor != 0)
        return 3;
    cc(66, 0);
    cc(64, 52);
    press(1);
    cc(66, 127);
    until(224);
    press(0);
    cc(64, 0);
    until(257);
    cc(67, 127);
    press(127);
    cc(66, 0);
    until(320);
    cc(64, 127);
    press(0);
    until(385);
    cc(67, 19);
    press(1);
    cc(66, 127);
    press(0);
    until(577);
    cc(67, 20);
    press(2);
    until(641);
    cc(67, 0);
    press(127);
    until(703);
    press(0);
    until(2401);
    cc(66, 0);
    cc(64, 0);
    until(3199);
    press(1);
    until(3200);
    press(0);
    until(3401);
    for (int k : keys) {
        piano.stopCourse(k);
        bank->stopCourse(k - 21);
    }
    const size_t stopped = cursor;
    until(3585);
    if (cursor != stopped)
        return 4;
    cc(64, 64);
    cc(67, 127);
    press(1);
    until(3841);
    cc(64, 0);
    press(0);
    until(5121);
    cc(67, 0);
    press(2);
    until(5185);
    press(0);
    until(length);
    _mm_setcsr(saved);
    for (float x : signal)
        if (!std::isfinite(x))
            return 5;
    FILE *file{};
    if (fopen_s(&file, argv[3], "wb") ||
        std::fwrite(signal.data(), sizeof(float), signal.size(), file) != signal.size() || std::fclose(file))
        return 6;
    if (fopen_s(&file, argv[4], "wb") ||
        std::fwrite(tape.data(), sizeof(Event), cursor, file) != cursor || std::fclose(file))
        return 7;
    std::printf("%zu %zu\n", cursor, stopped);
}
