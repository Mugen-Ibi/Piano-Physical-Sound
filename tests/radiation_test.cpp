#include "acoustics/radiation.h"
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <complex>
#include <iostream>
#include <numbers>
#include <random>
#include <stdexcept>
#include <vector>

namespace {
using Audio = std::vector<float>;
using Frame = std::array<float, 2>;
using Stereo = std::vector<Frame>;

void require(bool ok, const char *reason) {
    if (!ok)
        throw std::runtime_error(reason);
}

Audio noise(size_t count, float amplitude) {
    Audio samples(count);
    std::mt19937 rng(701);
    for (auto &s : samples)
        s = amplitude * (float(rng()) / 2147483648.f - 1);
    return samples;
}

Stereo render(piano::Radiation &engine, const Audio &input, size_t count, size_t block) {
    Stereo y(count);
    for (size_t base = 0; base < count; base += block)
        for (size_t j = base; j < std::min(base + block, count); ++j) {
            float bass = 2 * j < input.size() ? input[2 * j] : 0;
            float treble = 2 * j < input.size() ? input[2 * j + 1] : 0;
            engine.tick(bass, treble, y[j][0], y[j][1]);
        }
    return y;
}

double reference(size_t length, size_t samples) {
    const Audio ir = noise(4 * length, .01f);
    const Audio input = noise(2 * samples, .8f);
    piano::Radiation engine(48000, ir.data(), length, 48000);
    const size_t count = length + samples - 1;
    auto y = render(engine, input, count + 2189, 1024);
    double worst = 0;
    for (size_t n = 0; n < count; ++n) {
        double l = 0, r = 0;
        for (size_t k = n < samples ? 0 : n - samples + 1; k < std::min(length, n + 1); ++k) {
            double b = input[2 * (n - k)], t = input[2 * (n - k) + 1];
            l += b * ir[4 * k] + t * ir[4 * k + 2];
            r += b * ir[4 * k + 1] + t * ir[4 * k + 3];
        }
        const double error = std::max(std::abs(l - y[n][0]), std::abs(r - y[n][1]));
        require(error < 5.e-6 && std::isfinite(y[n][1]), "direct FIR mismatch");
        worst = std::max(worst, error);
    }
    for (size_t n = count; n < y.size(); ++n)
        require(y[n] == Frame{}, "residue beyond the last tap");
    require(render(engine, input, y.size(), 31) == y, "restart differs after natural silence");
    render(engine, input, samples + 39, 7);
    engine.reset();
    require(render(engine, input, y.size(), 127) == y, "reset or block size changes the result");
    return worst;
}

void impulse() {
    constexpr size_t length = 14400;
    auto ir = noise(4 * length, .1f);
    piano::Radiation engine(48000, ir.data(), length, 48000);
    for (size_t path = 0; path < 2; ++path) {
        Audio x(2 * 78);
        x[2 * 77 + path] = 1.e-12f;
        auto y = render(engine, x, 77 + length, 19);
        for (size_t i = 0; i < length; ++i)
            for (size_t ch = 0; ch < 2; ++ch)
                require(std::abs(y[77 + i][ch] * 1.e12 - ir[i * 4 + 2 * path + ch]) < 2.e-7,
                        "channel routing, latency or quiet tail");
    }
}

void sampleRates() {
    constexpr size_t length = 1937;
    Audio ir(length * 4);
    ir[0] = 1;
    ir[4 * 480 + 1] = -.75f;
    ir[4 * 960 + 2] = .5f;
    ir[4 * (length - 1) + 3] = -.2f;
    for (int rate : {44100, 48000, 96000}) {
        piano::Radiation engine(rate, ir.data(), length, 48000);
        for (size_t path = 0; path < 2; ++path) {
            Audio x(2);
            x[path] = 1;
            auto y = render(engine, x, 4096, 64);
            for (size_t ch = 0; ch < 2; ++ch) {
                double sum = 0, expected = 0;
                for (auto sample : y)
                    sum += sample[ch];
                for (size_t i = 0; i < length; ++i)
                    expected += ir[4 * i + 2 * path + ch];
                require(std::abs(sum - expected) < 1.e-6, "IR rate conversion changes DC gain");
            }
            // Check complex transfer, including timing, of the interior tap.
            for (double hz : {110., 440., 8000., 16000., 32000.}) {
                if (hz >= rate * .5)
                    continue;
                std::complex<double> actual{};
                double omega = -2 * std::numbers::pi * hz;
                for (size_t i = 0; i < y.size(); ++i)
                    actual += double(y[i][1 - path]) * std::polar(1., omega * i / rate);
                const double gain = hz > 24000 ? 0 : (path ? .5 : -.75);
                auto expected = gain * std::polar(1., omega * (path ? .02 : .01));
                require(std::abs(actual - expected) < .001, "IR rate conversion frequency response");
            }
        }
    }
}

void benchmark() {
    constexpr int rate = 96000, block = 1024, length = 14400;
    auto ir = noise(4 * length, .01f), x = noise(2 * block, 1);
    piano::Radiation engine(rate, ir.data(), length, 48000);
    using Clock = std::chrono::steady_clock;
    std::array<double, 512> us{};
    double checksum = 0, total = 0;
    for (int pass = -64; pass < int(us.size()); ++pass) {
        auto start = Clock::now();
        for (int i = 0; i < block; ++i) {
            float l, r;
            engine.tick(x[2 * i], x[2 * i + 1], l, r);
            checksum += l + r;
        }
        if (pass >= 0) {
            us[pass] = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
            total += us[pass];
        }
    }
    require(std::isfinite(checksum) && checksum != 0, "nonfinite or silent benchmark");
    std::sort(us.begin(), us.end());
    std::cout << "96 kHz, 1024 frames, 300 ms IR (us): mean " << total / us.size()
              << ", p99 " << us[us.size() * 99 / 100] << ", max " << us.back()
              << ", budget " << 1.e6 * block / rate << '\n';
}
} // namespace

int main() try {
    double worst = 0;
    for (size_t length : {1, 63, 64, 65, 128, 1023, 1024, 1025, 2048, 3157})
        worst = std::max(worst, reference(length, 5213));
    worst = std::max(worst, reference(14400, 2234));
    std::cout << "Max absolute FIR error " << worst << '\n';
    impulse();
    sampleRates();
    benchmark();
} catch (const std::exception &error) {
    std::cerr << error.what() << '\n';
    return 1;
}
