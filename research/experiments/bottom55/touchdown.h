// R55a. Bounded event storage and two independently selectable contact envelopes.
#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <vector>
namespace piano::study55 {
struct Dose {
    float rail{}, hiss{}, knock{};
};
struct Touchdown {
    struct Pending {
        Dose value{};
        unsigned generation{};
    };
    struct Slot {
        std::array<Pending, 88> pulses{};
        std::array<std::uint64_t, 2> occupied{};
    };
    unsigned now{};
    int rate{};
    std::vector<Slot> line;
    std::array<unsigned, 88> generation{};

    // FIR after the linear rail projection is equivalent, before rounding,
    // to applying the normalized force to every modal velocity input.
    struct Pair {
        float mid{}, side{};
    };
    std::array<Pair, 96> history{};
    std::array<double, 96> weights{};
    int span{}, last{};
    float rise{}, fall{}, normal{};

    void init(int fs, bool timing, double durationMs) {
        if (fs < 44100 || fs > 96000 || durationMs < 0. || durationMs > 1.)
            throw std::domain_error("R55a parameters");
        rate = fs;
        line.resize(timing ? 1 + int(std::ceil(.039 * rate)) : 0);
        span = int(std::round(.001 * rate * durationMs));
        double sum = 0.;
        for (int j = 0; j < span; ++j) {
            const double u = 3.14159265358979323846 * (j + .5) / span;
            weights[j] = std::sin(u);
            sum += weights[j];
        }
        for (int j = 0; j < span; ++j)
            weights[j] /= sum;
        const float dt = 1.f / fs;
        const double a = 1.f - 190 * dt;
        fall = std::exp(-1000.f * dt);
        const double b = fall;
        const double power = 1. / (1. - a * a);
        normal = float(std::sqrt(power / (power + 1. / (1. - b * b) - 2. / (1. - a * b))));
        reset();
    }
    void reset() {
        last = 0;
        now = 0;
        generation.fill(0);
        history.fill({});
        for (auto &s : line)
            s.occupied.fill(0);
        rise = 0;
    }
    void cancel(int k) { ++generation[k]; }
    int wait(float speed) const {
        // Pressed-key fit of Goebl et al., Fig. 7. No negative lookahead.
        double ms = 14.63 * std::pow(double(speed), -.4158) - 11.05;
        return int(std::round(std::clamp(ms, 0., 39.) * .001 * rate));
    }
    void later(int k, int shift, Dose impulse) {
        auto &s = line[(now + shift) % line.size()];
        auto &event = s.pulses[k];
        const auto bit = std::uint64_t{1} << (k % 64);
        auto &word = s.occupied[k / 64];
        if (!(word & bit) || generation[k] != event.generation)
            event = {{}, generation[k]};
        word |= bit;
        event.value.rail += impulse.rail;
        event.value.hiss += impulse.hiss;
        event.value.knock += impulse.knock;
    }
    template <class Receiver> void advance(Receiver put) {
        auto &s = line[now];
        for (int row = 0; row < 2; row++) {
            auto &word = s.occupied[row];
            while (word) {
                const int k = 64 * row + std::countr_zero(word);
                const auto &event = s.pulses[k];
                if (generation[k] == event.generation)
                    put(k, event.value);
                word &= word - 1;
            }
        }
        if (++now == line.size())
            now = 0;
    }
    void soften(float &mid, float &side) {
        history[last] = {mid, side};
        double a = 0., b = 0.;
        int i = last;
        for (int j = 0; j < span; ++j) {
            a += history[i].mid * weights[j];
            b += history[i].side * weights[j];
            if (--i < 0)
                i = span - 1;
        }
        if (++last == span)
            last = 0;
        mid = float(a);
        side = float(b);
    }
    float opening(float raw) {
        const float v = normal * (raw - rise);
        rise *= fall;
        return v;
    }
};
} // namespace piano::study55
