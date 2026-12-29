// R38l. Physical one-sample snapshots. The fork is selected by the include
// directory. No clocks or tracing are inserted into the measured engine.
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <array>
#include <bit>
#include <memory>
#include <vector>
#include "physics/strings.cpp"

namespace {
using namespace piano::physics;
using U = std::uint32_t;
using Count = unsigned long long;
constexpr int N = 32, repeats = 64, rate = 96000;
enum Moment : int { initial, impact, transition, following, ring, retrigger, moments };

void require(bool ok) {
    if (!ok)
        std::abort();
}
template<class T> void emit(const T &item) {
    require(std::fwrite(&item, 1, sizeof(item), stdout) == sizeof(item));
}

Count qpc() {
    LARGE_INTEGER time;
    require(QueryPerformanceCounter(&time) != 0);
    return Count(time.QuadPart);
}
Count cycles() {
    Count value{};
    require(QueryThreadCycleTime(GetCurrentThread(), &value) != 0);
    return value;
}
struct Cost {
    Count ticks{}, clock{};
};
static_assert(sizeof(Cost) == 16);

struct Snapshot {
    Key key{};
    Damper damper{};
    void restore(const Key &source) {
        key = source;
        damper = *source.damperState;
        key.damperState = &damper;
    }
};

struct Out {
    float l{}, r{}, bass{}, high{}, event{};
    BridgeField field{};
    void clear() {
        l = r = bass = high = event = 0;
        field.reset(1);
    }
};

// Keep the same width-specific rail decision as Bank::block with full lift.
__declspec(noinline) void advance(Key &key, Out &out) {
    const float lift = 1;
    constexpr auto rail = lanes == 8 ? Key::Rail::full : Key::Rail::other;
    auto run = [&]<int S>() {
        key.run<S>(&out.l, &out.r, 1, &lift, &out.bass, &out.high, out.field, rail);
    };
    switch (key.strings) {
    case 1: run.template operator()<1>(); break;
    case 2: run.template operator()<2>(); break;
    default: run.template operator()<3>(); break;
    }
}

__declspec(noinline) void hit(Key &key, bool repeated, Out &out) {
    out.event = repeated ? key.strike(75.f, 1.f, .61f) : key.strike(112.f, 0.f, 1.10f);
}

__declspec(noinline) void perform(int action, Snapshot *copy, Out *bus) {
    if (action == initial || action == retrigger) {
        for (int i = 0; i < N; ++i)
            hit(copy[i].key, action == retrigger, bus[i]);
    } else {
        for (int i = 0; i < N; ++i)
            advance(copy[i].key, bus[i]);
    }
}

U word(float value) {
    const auto u = std::bit_cast<U>(value);
    require((u & 0x7f800000u) != 0x7f800000u);
    return u;
}
using Visible = std::array<U, 20>;
Visible view(const Key &k, const Out &x) {
    const auto &f = x.field;
    return {U(k.midi), U(k.strings), U(k.count), U(k.contact), U(k.life),
            word(k.xh), word(k.vh), word(k.motion), word(k.bx), word(k.compression),
            word(x.l), word(x.r), word(x.bass), word(x.high), word(x.event), word(f.common[0]),
            word(f.contrast[0]), word(f.contact[0]), word(f.upper[0]), word(f.local[k.midi - 21][0])};
}

void checkState(const Key &k, int action, bool before) {
    require(k.life > 0 || (before && action == initial));
    const bool contact = before ? action == impact : action == initial || action == retrigger || action == impact;
    require((k.contact > 0) == contact);
#ifdef CHECK_PACKED
    if (!(before && action == initial)) {
        const bool packed = before ? action >= following : (action >= transition && action <= ring);
        require(k.precise && (k.freeActive == packed));
    }
#endif
}

void test(int midi) {
    auto bank = std::make_unique<Bank>(rate);
    auto &k = bank->keys[midi - 21];
    auto steps = std::make_unique<Out>();
    std::vector<Snapshot> before(moments), copies(N);
    std::vector<Out> buses(N);
    before[initial].restore(k);
    hit(k, false, *steps);
    before[impact].restore(k);
    U age = 0;
    while (k.contact > 0) {
        require(++age <= rate / 20 && k.life > 0);
        steps->clear();
        advance(k, *steps);
    }
    require(age > 1);
    before[transition].restore(k);
    for (int i = 0; i < 64; ++i) {
        steps->clear();
        advance(k, *steps);
        if (!i)
            before[following].restore(k);
    }
    before[ring].restore(k);
    before[retrigger].restore(k);
    std::array<Visible, moments> reference{};
    Cost measures[repeats][moments]{};
    for (int rep = -1; rep < repeats; ++rep) {
        for (int j = 0; j < moments; ++j) {
            const int action = (j + rep + 1) % moments;
            const auto &src = before[action].key;
            checkState(src, action, true);
            for (int i = 0; i < N; ++i) {
                copies[i].restore(src);
                buses[i].clear();
            }
            const auto t = qpc(), c = cycles();
            perform(action, copies.data(), buses.data());
            const auto used = cycles() - c, elapsed = qpc() - t;
            if (rep >= 0)
                measures[rep][action] = {elapsed, used};
            for (int i = 0; i < N; ++i) {
                const auto &key = copies[i].key;
                checkState(key, action, false);
                const auto outcome = view(key, buses[i]);
                if (rep == -1 && !i)
                    reference[action] = outcome;
                require(reference[action] == outcome);
            }
        }
    }
    emit(age);
    emit(reference);
    emit(measures);
}
} // namespace

int main() {
    require(_setmode(_fileno(stdout), _O_BINARY) != -1);
    const unsigned saved = _mm_getcsr();
    _mm_setcsr(0x9fc0u);
    LARGE_INTEGER hz;
    require(QueryPerformanceFrequency(&hz) && hz.QuadPart > 0);
    const U header[]{0x38334c52, U(lanes), N, repeats, U(sizeof(Key)), U(sizeof(Bank)),
                     rate, U(_MSC_FULL_VER), U(hz.QuadPart)};
    emit(header);
    for (int midi : {21, 40, 64, 96})
        test(midi);
    std::array<Cost, 512> empty{};
    for (auto &m : empty) {
        const auto t = qpc(), c = cycles();
        const auto used = cycles() - c;
        m = {qpc() - t, used};
    }
    emit(empty);
    _mm_setcsr(saved);
    require(std::fflush(stdout) == 0);
}
