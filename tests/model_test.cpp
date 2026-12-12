#include "piano.h"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <numbers>
#include <stdexcept>
#include <vector>

namespace {
void require(bool ok, const char *msg) {
    if (!ok)
        throw std::runtime_error(msg);
}
using Audio = std::vector<float>;
Audio take(piano::Piano &p, int frames, int block = 256) {
    Audio a(2 * frames);
    for (int i = 0; i < frames; i += block)
        p.render(a.data() + 2 * i, std::min(block, frames - i));
    return a;
}
double level(const Audio &a) {
    double energy = 0;
    for (double x : a) {
        require(std::isfinite(x) && std::abs(x) <= .991, "nonfinite or out of bounds");
        energy += x * x;
    }
    return 10 * std::log10(energy / a.size() + 1e-18);
}
// Stereo energy below F1 during and after the blow. Sum the two powers
// separately so a spatial phase difference cannot erase an impact.
double impactShare(const Audio &a, int rate, int startMs, int endMs) {
    int start = rate * startMs / 1000, n = rate * endMs / 1000 - start;
    constexpr double tau = 2 * std::numbers::pi;
    double band = 0, total = 0;
    std::vector<double> window(n);
    for (int ch = 0; ch < 2; ++ch) {
        for (int i = 0; i < n; ++i) {
            window[i] = a[2 * (start + i) + ch] * (.5 - .5 * std::cos(tau * i / n));
            total += window[i] * window[i];
        }
        for (int bin = (810 * n + rate - 1) / rate; bin * rate < 1120 * n; ++bin) {
            double re = 0, im = 0;
            for (int i = 0; i < n; ++i) {
                double angle = tau * bin * i / n;
                re += window[i] * std::cos(angle);
                im += window[i] * std::sin(angle);
            }
            band += 2 * (re * re + im * im) / n;
        }
    }
    return 10 * std::log10(band / total);
}
double tail(int cc, int value, int mode = 0) {
    piano::Piano p(48000);
    p.noteOn(48, 79);
    take(p, 6000);
    if (mode == 1)
        p.noteOff(48);
    p.control(cc, value);
    p.noteOff(48);
    take(p, 18000);
    return level(take(p, 12000));
}
} // namespace
int main() try {
    piano::Piano piano(48000);
    require(level(take(piano, 4800)) < -170, "no silent idle");
    piano.reset();
    piano.noteOn(69, 85);
    auto a = take(piano, 48000);
    piano.reset();
    piano.noteOn(69, 85);
    auto b = take(piano, 48000, 31);
    require(a == b, "render depends on buffer size");
    auto released = [&](int block) {
        piano.reset();
        piano.noteOn(57, 94);
        take(piano, 7600, block);
        piano.noteOff(57);
        return take(piano, 96000, block);
    };
    auto tail1 = released(256), tail2 = released(31);
    for (size_t i = 0; i < tail1.size(); ++i)
        require(std::abs(tail1[i] - tail2[i]) < 1.e-7f, "tail depends on buffer size");
    // Zero crossings also count the upper partials during unison minima.
    // Require a strong 440 Hz spectral line in each channel independently.
    for (int ch : {0, 1}) {
        double best = 0, peak = 0;
        for (double f = 428; f <= 452; f += .25) {
            double re = 0, im = 0, energy = 0;
            for (int j = 2400; j < 31200; ++j) {
                double phase = 2 * std::numbers::pi * j * f / 48000;
                double s = a[2 * j + ch];
                re += s * std::cos(phase);
                im += s * std::sin(phase);
                energy += s * s;
            }
            double fraction = 2 * (re * re + im * im) / (28800 * energy);
            if (fraction > best) {
                peak = f;
                best = fraction;
            }
        }
        require(std::abs(peak - 440) <= 2 && best > .12, "A4 fundamental");
    }
    double dry = tail(64, 0), half = tail(64, 64), wet = tail(64, 127), sost = tail(66, 127),
           late = tail(66, 127, 1);
    require(half > dry + 3 && wet > half + 3 && sost > late + 18, "half pedal or sostenuto");
    piano::Piano p(48000);
    auto sympathy = [&](float amount) {
        p.reset();
        p.setParams({1, 1, amount, 0});
        p.control(64, 127);
        p.noteOn(40, 80);
        return take(p, 72000);
    };
    auto sym = sympathy(1), orig = sympathy(0);
    for (size_t i = 0; i < sym.size(); ++i)
        sym[i] -= orig[i];
    double induced = level(sym) - level(orig);
    require(induced > -55 && induced < -10, "passive bank");
    p.control(120, 0);
    require(level(take(p, 12000)) < -170, "all sound off");
    std::cout << "{\"release_dbfs\":" << dry << ",\"half_dbfs\":" << half << ",\"sustain_dbfs\":" << wet
              << ",\"sostenuto_dbfs\":" << sost << ",\"late_sostenuto_dbfs\":" << late
              << ",\"resonance_difference_db\":" << induced << "}\n";
    for (int rate : {44100, 48000, 96000}) {
        piano::Piano q(rate);
        double knock = 0, sustain = 0;
        for (int key : {93, 96, 101, 104, 108}) {
            q.reset();
            q.noteOn(key, 102);
            auto strike = take(q, rate * 12 / 100, 37);
            knock += impactShare(strike, rate, 0, 25) / 5;
            sustain += impactShare(strike, rate, 60, 120) / 5;
            q.reset();
            q.noteOn(key, 102);
            require(strike == take(q, rate * 12 / 100), "treble reset or block size");
        }
        std::cout << "{\"rate\":" << rate << ",\"knock_share_db\":" << knock
                  << ",\"knock_sustain_db\":" << sustain << "}\n";
        require(knock > -19 && knock < -5 && sustain < knock - 10, "treble impact spectrum");
        q.control(120, 0);
        require(level(take(q, rate / 10)) < -170, "treble mute");
        double lowestSpan = 1000, largestJump = 0;
        double prev[5]{};
        int issues = 0;
        for (int key = 21; key <= 108; ++key) {
            int i = 0;
            double db[5]{};
            for (int v : {15, 32, 76, 116, 127}) {
                q.reset();
                q.noteOn(key, v);
                level(take(q, rate / 50));
                db[i] = level(take(q, rate * 18 / 100));
                if (i && db[i] <= db[i - 1])
                    ++issues;
                if (key > 21)
                    largestJump = std::max(largestJump, std::abs(prev[i] - db[i]));
                prev[i] = db[i];
                ++i;
            }
            lowestSpan = std::min(lowestSpan, db[3] - db[1]);
        }
        std::cout << "{\"rate\":" << rate << ",\"min_ff_pp_db\":" << lowestSpan
                  << ",\"inversions\":" << issues << ",\"max_step_db\":" << largestJump << "}\n";
        require(!issues && lowestSpan > 16 && largestJump < 6, "uneven dynamics");
        q.reset();
        q.setParams({2, 1.5f, 2, 2});
        q.control(64, 127);
        for (int i = 0; i < 88; ++i)
            q.noteOn(21 + i, 127);
        level(take(q, rate));
        for (int i = 0; i < 88; ++i)
            q.noteOff(i + 21);
        q.control(64, 0);
        level(take(q, rate * 2));
        q.reset();
        q.setParams({2, .5f, 2, 2});
        q.control(67, 127);
        for (int i = 0; i < 400; ++i) {
            q.noteOn(89 + i % 20, 1 + i % 127);
            level(take(q, rate / 300));
        }
    }
} catch (const std::exception &e) {
    std::cerr << e.what() << "\n";
    return 1;
}
