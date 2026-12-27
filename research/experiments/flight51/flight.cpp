// R51c: isolate a single course. The bridge load is output-only in this bank.
// Use a unity projection to read each contact force before its radiation gain.
#include "physics/strings.cpp"
#include <fstream>
#include <iomanip>
#include <iostream>

using namespace piano::physics;

namespace {
struct Hit {
    int first{-1}, last{-1}, crossings{}, above{};
    double impulse{}, previous{}, peak{};
    void add(float force, int index, float dt) {
        if (!std::isfinite(force) || force < 0.f || force > 950.f)
            throw std::runtime_error("Bad force");
        if (force > 0.f) {
            if (first < 0)
                first = index;
            last = index;
            peak = std::max(peak, double(force));
            impulse += double(force) * dt;
            above++;
            if (previous == 0)
                crossings++;
        }
        previous = force;
    }
};

void advance(Bank &bank, int n, float lift, float dt, Hit &hit, int base) {
    for (int i = 0; i < n; i += BridgeField::frames) {
        BridgeField::Buffer l{}, r{}, lower{}, upper{}, pedal{};
        pedal.fill(lift);
        int frames = std::min(n - i, BridgeField::frames);
        bank.block(l.data(), r.data(), frames, pedal.data(), lower.data(), upper.data());
        for (int j = 0; j < frames; ++j)
            hit.add(bank.bridge.contact[j], base + i + j, dt);
    }
}

template<class Course>
std::pair<int, float> approach(const Course &key) {
    if constexpr (requires { key.approach; key.slowing; })
        return {key.approach, key.slowing};
    return {0, 0.f};
}

void test(Bank &bank, std::ostream &out, int tag, int midi, int v, int ioi, int gap, float pedal) {
    bank.reset();
    auto &key = bank.keys[midi - 21];
    key.contactGain = 1.f;
    for (int j = 0; j < 2; ++j) {
        const int duration = j ? 4800 : ioi;
        const int hold = j ? duration : ioi - gap;
        const int overlap = key.contact;
        const float before = key.vh;
        const float initial = key.strike(float(v), 0.f, 1.f);
        const auto [steps, accel] = approach(key);
        const double plane = key.xh;
        const double clearance = -key.compression;
        Hit hit;
        advance(bank, hold, pedal, key.dt, hit, 0);
        if (!j) {
            key.damperState->held = false;
            advance(bank, gap, pedal, key.dt, hit, hold);
        }
        // If the wire hits during approach, account for the current
        // half-step acceleration up to that sample and no further.
        double arrival = initial;
        if (hit.first >= 0 && hit.first < steps)
            arrival += double(accel) * key.dt * (steps - hit.first - .5);
        const double momentum = double(key.felt.mass) * (arrival - key.vh);
        out << tag << ' ' << j << ' ' << initial << ' ' << steps << ' ' << plane << ' ' << clearance
            << ' ' << hit.first << ' ' << hit.last << ' ' << hit.above << ' ' << hit.crossings
            << ' ' << hit.peak << ' ' << hit.impulse << ' ' << momentum << ' ' << key.vh
            << ' ' << overlap << ' ' << (j && overlap ? before : 0.f) << ' ' << key.contact << '\n';
    }
}
} // namespace

int main(int argc, char **argv) {
    if (argc != 2)
        return 1;
    auto bank = std::make_unique<Bank>(48000);
    std::ofstream out(argv[1]);
    out << std::setprecision(17);
    int tag{}, key{}, velocity{}, ioi{}, gap{}, pedal{};
    while (std::cin >> tag >> key >> velocity >> ioi >> gap >> pedal) {
        if (key < 21 || key > 108 || velocity < 1 || velocity > 127 || gap < 0 || ioi <= gap ||
            (pedal != 0 && pedal != 1))
            return 2;
        test(*bank, out, tag, key, velocity, ioi, gap, float(pedal));
    }
    out.close();
    return std::cin.eof() && out ? 0 : 3;
}
