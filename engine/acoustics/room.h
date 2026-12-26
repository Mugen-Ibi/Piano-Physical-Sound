#pragma once
#include <algorithm>
#include <array>
#include <cmath>
#include <numbers>
#include <vector>

namespace piano::physics {
struct Delay {
    std::vector<float> data;
    size_t pos = 0;
    float low = 0, alpha = .58f;
    float residual = 0, history = 0;
    // Calibrated lengths are in 48 kHz samples. A first-order all-pass
    // interpolates the fractional delay without damping the feedback loop.
    void tune(int samples, int rate) {
        const double total = samples * (double(rate) / 48000);
        const auto whole = size_t(total + .5) - 1;
        const double d = total - whole; // 0.5 to 1.5 samples
        residual = float((1 - d) / (1 + d));
        data.resize(whole);
    }
    float tap() {
        const float x = data[pos];
        const float value = residual * x + history;
        history = x - residual * value;
        return value;
    }
    void reset() {
        pos = 0;
        low = history = 0;
        std::fill(data.begin(), data.end(), 0.f);
    }
    float read() {
        low += alpha * (tap() - low);
        return low;
    }
    void write(float a) {
        data[pos] = a;
        if (++pos == data.size())
            pos = 0;
    }
    float scatter(float x, float k) {
        float y = tap() - k * x;
        write(x + k * y);
        return y;
    }
};

struct Room {
    // A short, close response drives eight longer diffuse paths. The two
    // stages share neither state nor feedback. All storage is preallocated.
    std::array<Delay, 8> paths, hall;
    std::array<Delay, 4> scatter;
    std::array<float, 8> wall{};
    float lowMid{}, lowSide{}, corner{}, edge{};
    struct Reflection {
        float first{}, second{}, nearLow{};
    };
    Reflection left{}, right{};

    explicit Room(int rate) {
        // Keep the short paths' low-frequency group delays in seconds.
        int i = 0;
        for (auto &d : paths)
            d.alpha = .58f / (.58f + .42f * rate / 48000.f);
        for (int n : {821, 1026, 1282, 1537, 1794, 2004, 2286, 2549})
            paths[i++].tune(n, rate);

        // Frequency-dependent wall absorption. Match the loop loss per
        // second at DC and 4 kHz, even for unequal delays and device rates.
        constexpr double tLow = 1.85, tHigh = 1.49;
        const double omega = 2 * std::numbers::pi * 4000 / rate;
        const double decay = std::log(1000.);
        i = 0;
        for (int n : {2682, 2834, 3006, 3320, 3864, 4524, 4980, 5610}) {
            const double travel = n / 48000.;
            const double loss = std::expm1(2 * decay * travel * (1 / tHigh - 1 / tLow));
            hall[i].tune(n, rate);
            hall[i].alpha = float(2 / (1 + std::sqrt(1 + 2 * loss / (1 - std::cos(omega)))));
            wall[i++] = float(std::exp(-decay * travel / tLow));
        }
        i = 0;
        for (int n : {97, 269, 151, 319})
            scatter[i++].tune(n, rate);
        const float t = std::tan(std::numbers::pi_v<float> * 460.f / rate);
        corner = t / (1 + t);
        const float u = std::tan(std::numbers::pi_v<float> * 1200.f / rate);
        edge = u / (1 + u);
    }
    void reset() {
        for (auto &d : paths)
            d.reset();
        for (auto &d : hall)
            d.reset();
        for (auto &d : scatter)
            d.reset();
        lowMid = lowSide = 0;
        left = right = {};
    }
    static void butterfly(float &a, float &b) {
        const float x = a;
        a = x + b;
        b = x - b;
    }
    static float lowpass(float x, float coefficient, float &state) {
        const float v = (x - state) * coefficient;
        const float y = v + state;
        state = v + y;
        return y;
    }
    void late(float &l, float &r, const float *input) {
        float b[8];
        for (int i = 0; i < 8; ++i)
            b[i] = hall[i].read() * wall[i];
        // Orthogonal pickups before the feedback transform.
        float m = b[0] - b[2] + b[4] + b[6] - b[1] - b[3] + b[5] - b[7];
        float s = b[0] + b[2] - b[4] + b[6] + b[1] - b[3] + b[5] + b[7];

        // Normalized Hadamard transform followed by a cyclic permutation.
        for (int i = 0; i < 8; i += 2)
            butterfly(b[i], b[i + 1]);
        for (int i = 0; i < 8; i += 4) {
            butterfly(b[i], b[i + 2]);
            butterfly(b[i + 1], b[i + 3]);
        }
        for (int i = 0; i < 4; ++i)
            butterfly(b[i], b[i + 4]);
        constexpr float norm = .35355339f; // 1/sqrt(8)
        for (int i = 0; i < 8; ++i)
            hall[i].write(input[i] + norm * b[(i + 5) % 8]);

        // Colour and diffuse only the readout, outside the feedback loop.
        m = .89f * m + .14f * lowpass(m, corner, lowMid);
        s = .91f * s + .18f * lowpass(s, corner, lowSide);
        m = scatter[1].scatter(scatter[0].scatter(m, .58f), -.63f);
        s = scatter[3].scatter(scatter[2].scatter(s, -.57f), .66f);
        l = .085f * (m + s);
        r = .085f * (m - s);
    }
    void reflect(float &out, Reflection &state, float early, float diffuse, float amount) const {
        // At the instrument a little scattered treble persists after the
        // short paths decay. Reduce the same band in the early reflections.
        // At the hall position retain the full, unfiltered late field.
        const float depth = std::max(0.f, amount - 1);
        const float close = 1 - depth;
        const float wet = std::min(1.f, amount);
        float high = diffuse - lowpass(diffuse, edge, state.first);
        high -= lowpass(high, edge, state.second);
        out += depth * diffuse + .20f * (wet * close) * high;
        const float low = lowpass(early, edge, state.nearLow);
        out += (wet + .08f * depth) * (early + close * ((.90f - 1) * early + .10f * low));
    }
    void process(float &l, float &r, float amount) {
        float a[8], sumAll = 0;
        for (int i = 0; i < 8; ++i) {
            a[i] = paths[i].read();
            sumAll += a[i];
        }
        for (int i = 0; i < 8; ++i)
            paths[i].write(((i & 1) ? r : l) * ((i & 2) ? 1.f : -1.f) + .753f * (.25f * sumAll - a[i]));

        // The control is entirely downstream of the filters. Its setting
        // never alters their history, even while the room is bypassed.
        float dl, dr;
        late(dl, dr, a);
        constexpr float send = 1.30f * .086f;
        reflect(l, left, send * (a[0] + a[3] - a[5] + a[6]), dl, amount);
        reflect(r, right, send * (a[1] - a[2] + a[4] + a[7]), dr, amount);
    }
};
} // namespace piano::physics
