#include "atelier/piano.h"
#include "physics/strings.h"
#include "parameters/keyboard.h"
#include <algorithm>
#include <cmath>
#include <cstring>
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
void receiverPartitions(piano::Backend backend) {
    if (!piano::available(backend))
        return;
    constexpr int rate = 44100;
    piano::Piano p(rate, backend);
    auto play = [&](int block, bool pulses) {
        p.reset();
        Audio out(2 * rate);
        int pos = 0;
        auto until = [&](int end) {
            while (pos < end) {
                const int n = std::min(end - pos, block - pos % block);
                p.render(out.data() + 2 * pos, n);
                pos += n;
            }
        };
        if (pulses) {
            // Reopen after seating. Some blocks straddle the first nonzero lift.
            p.noteOn(97, 127);
            until(320);
            p.noteOff(97);
            for (int i = 0; i < 11; ++i) {
                const int start = int(std::nearbyint(rate * (15 + 73 * i) / 1000.0));
                until(start);
                p.control(64, 127);
                until(start + 88);
                p.control(64, 0);
            }
        } else {
            // R49b2. The last pedal release lets quiet receivers go to sleep.
            p.control(64, 127);
            p.noteOn(97, 113);
            until(4851);
            p.noteOff(97);
            until(6174);
            p.control(67, 94);
            until(6394);
            p.noteOn(97, 26);
            until(9261);
            p.control(64, 48);
            until(10584);
            p.noteOff(97);
            until(12789);
            p.control(67, 0);
            until(14994);
            p.noteOn(97, 73);
            until(22050);
            p.noteOff(97);
            until(26901);
            p.control(64, 0);
        }
        until(rate);
        return out;
    };
    for (bool pulses : {false, true}) {
        auto reference = play(rate, pulses);
        require(level(reference) > -100, "silent receiver partition test");
        for (int block : {257, 1}) {
            auto split = play(block, pulses);
            require(std::memcmp(reference.data(), split.data(), split.size() * sizeof(float)) == 0,
                    "receiver sleep or wake depends on buffer size");
        }
    }
}
void shortRelease(int rate) {
    using namespace piano::physics;
    const float step = damperStep(56, 1.f / rate);
    float travel = damperLift(3.f), alternate = travel;
    settleDamper(alternate, step, rate / 100);
    for (int j = 0; j < rate / 100; ++j)
        require(damperHeight(travel, step, true) == 1, "short strike lost damper support");
    require(travel == alternate && travel > 1, "settling time depends on block size");
    float previous = 1;
    for (int j = 0; j < rate / 10; ++j) {
        float height = damperHeight(travel, step, false);
        require(height >= 0 && height <= previous, "damper rose on release");
        previous = height;
    }
    require(previous == 0, "unseated damper after short strike");
    piano::Piano p(rate);
    auto play = [&](int block, bool duplicate) {
        p.reset();
        for (int k : {37, 70, 71, 86, 96, 108})
            p.noteOn(k, 81);
        take(p, rate * 17 / 1000, block);
        for (int k : {37, 70, 71, 86, 96, 108})
            p.noteOff(k);
        take(p, rate / 40, block);
        if (duplicate)
            p.noteOff(86);
        // Catch one returning key but let its neighbour land.
        p.noteOn(96, 42);
        return take(p, rate / 8, block);
    };
    auto a = play(256, false), b = play(7, true);
    require(level(a) > -100 && level(b) > -100, "silent short strike");
    for (size_t i = 0; i < a.size(); ++i)
        require(std::abs(a[i] - b[i]) < 1.e-6f, "delayed key landing moved or fired twice");
    p.noteOff(96);
    p.control(120, 0);
    require(level(take(p, rate / 10)) < -170, "delayed landing survived reset");
}
// Sum the two powers separately so a spatial phase difference cannot
// erase the energy in a frequency band.
double bandShare(const Audio &a, int rate, int startMs, int endMs, double low, double high,
                 bool absolute = false) {
    int start = rate * startMs / 1000, n = rate * endMs / 1000 - start;
    constexpr double tau = 2 * std::numbers::pi;
    double band = 0, total = 0;
    std::vector<double> window(n);
    for (int ch = 0; ch < 2; ++ch) {
        for (int i = 0; i < n; ++i) {
            window[i] = a[2 * (start + i) + ch] * (.5 - .5 * std::cos(tau * i / n));
            total += window[i] * window[i];
        }
        for (int bin = int(std::ceil(low * n / rate)); double(bin) * rate < high * n; ++bin) {
            double re = 0, im = 0;
            for (int i = 0; i < n; ++i) {
                double angle = tau * bin * i / n;
                re += window[i] * std::cos(angle);
                im += window[i] * std::sin(angle);
            }
            band += 2 * (re * re + im * im) / n;
        }
    }
    // A periodic Hann has mean square 3/8 per channel.
    return 10 * std::log10(band / (absolute ? .75 * n : total));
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
    for (auto backend : {piano::Backend::SSE2, piano::Backend::AVX2})
        receiverPartitions(backend);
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
        shortRelease(rate);
        piano::Piano q(rate);
        // In this bass bichord the sum frequency is clear of H27 and H28.
        // Lock its level and the nearby strike node independently of tuning.
        constexpr int bassKey = 29;
        q.noteOn(bassKey, 102);
        auto bass = take(q, rate, 137);
        q.reset();
        q.noteOn(bassKey, 102);
        require(bass == take(q, rate, 64), "bass reset or block size");
        auto mode = [](int n) {
            using namespace piano::physics;
            return partial(fundamental(bassKey), stiffness(bassKey), n);
        };
        double sumHz = mode(13) + mode(15);
        double axial = bandShare(bass, rate, 60, 860, sumHz - 5, sumHz + 5);
        double node = bandShare(bass, rate, 60, 860, mode(8) - 5, mode(8) + 5);
        std::cout << "{\"rate\":" << rate << ",\"sum_13_15_db\":" << axial
                  << ",\"wound_h8_db\":" << node << "}\n";
        require(axial > -25 && axial < -5 && node < -24 && node > -50, "wound bass spectrum");
        // In middle C, f6 + f7 is well below the stiff thirteenth partial.
        // Inspect the attack and the aftersound, with different block sizes.
        auto middle = [&](int velocity, int block) {
            q.reset();
            q.noteOn(60, velocity);
            return take(q, rate, block);
        };
        auto forte = middle(102, 137);
        require(forte == middle(102, 64), "middle register reset or block size");
        auto mixed = [&](const Audio &a, int begin, int end) {
            using namespace piano::physics;
            double hz = partial(fundamental(60), stiffness(60), 6) + partial(fundamental(60), stiffness(60), 7);
            return bandShare(a, rate, begin, end, hz - 9, hz + 9);
        };
        double early = mixed(forte, 50, 350), lateSum = mixed(forte, 380, 850);
        double soft = mixed(middle(48, 37), 50, 350);
        std::cout << "{\"rate\":" << rate << ",\"sum_6_7_db\":" << early << ",\"late_sum_6_7_db\":" << lateSum
                  << ",\"soft_sum_6_7_db\":" << soft << "}\n";
        require(early > -48 && early < -29 && lateSum > -54 && lateSum < -31 && soft < early - 6,
                "middle register strain response");
        // The body resonates well below middle C. Its contribution should
        // fall away while the string is still ringing.
        const double bed = bandShare(forte, rate, 0, 100, 80, 120);
        const double tail = bandShare(forte, rate, 430, 760, 80, 120);
        auto chord = [&](int block) {
            q.reset();
            for (int key : {55, 60, 64, 67, 71})
                q.noteOn(key, 102);
            auto first = take(q, rate / 500, block);
            q.noteOn(74, 90);
            auto later = take(q, rate / 4, block);
            first.insert(first.end(), later.begin(), later.end());
            return first;
        };
        auto cluster = chord(103);
        require(cluster == chord(29), "shared keybed reset or block size");
        const double chordBed = bandShare(cluster, rate, 0, 100, 80, 120);
        std::cout << "{\"rate\":" << rate << ",\"bed_db\":" << bed << ",\"bed_tail_db\":" << tail
                  << ",\"bed_chord_db\":" << chordBed << "}\n";
        require(bed > -30 && bed < -17 && tail < bed - 10 && std::abs(chordBed - bed) < 5,
                "body resonance decay or chord balance");
        // Check the change in second-partial colour across the short-wire
        // transition and the timing of the first deep beat in E-flat 5.
        auto secondShare = [&](int key) {
            q.reset();
            q.noteOn(key, 102);
            const double hz = 2 * piano::physics::fundamental(key);
            return bandShare(take(q, rate / 5), rate, 40, 160, hz - 65, hz + 65);
        };
        const double eb = secondShare(75), upperA = secondShare(81);
        q.reset();
        q.noteOn(75, 102);
        auto windowLevel = [&](int skipMs) {
            take(q, rate * skipMs / 1000);
            return level(take(q, rate * 120 / 1000));
        };
        const double onset = windowLevel(40);
        const double body = windowLevel(115) - onset;
        const double decay = windowLevel(320) - onset;
        std::cout << "{\"rate\":" << rate << ",\"eb5_second_db\":" << eb << ",\"a5_second_db\":" << upperA
                  << ",\"eb5_body_db\":" << body << ",\"eb5_decay_db\":" << decay << "}\n";
        require(eb > -16 && eb < -6 && upperA < -12 && upperA > -24, "second partial transition");
        require(body > -14 && body < -5 && decay < body - 7, "early unison cancellation");
        // Check a range of damped treble keys, including those between
        // the melody notes. The hard stroke should gain brilliance without
        // masking the decay. Bounds are regression margins for this model.
        auto edge = [&](int velocity) {
            double sum = 0;
            for (int key : {76, 79, 80, 81, 83, 85, 88}) {
                q.reset();
                q.noteOn(key, velocity);
                sum += bandShare(take(q, rate / 20), rate, 3, 48, 1600, 3600);
            }
            return sum / 7;
        };
        const double light = edge(62), hard = edge(112);
        require(light > -24 && light < -20 && hard > -18 && hard < -14.5 && hard > light + 4,
                "treble attack spectrum across velocities");

        // The upper partials of the wound strings remain audible as the
        // initial low modes die away. Include notes outside the Adagio.
        double color = 0;
        for (int key : {29, 31, 32, 36, 38}) {
            q.reset();
            q.noteOn(key, 62);
            color += bandShare(take(q, rate * 11 / 10), rate, 850, 1050, 800, 1500) / 5;
        }
        require(color > -15 && color < -10, "held bass partials");
        // A slowly decaying lateral mode used to overtake several
        // wound-string partials. Check that the energy stays centered
        // on the predicted bending curve as the sound opens up.
        for (int k : {31, 32, 35, 38, 40}) {
            using namespace piano::physics;
            q.reset();
            q.noteOn(k, 76);
            const auto held = take(q, rate * 6 / 5);
            for (int n : {10, 12, 14}) {
                const double hz = partial(fundamental(k), stiffness(k), n);
                const double core = bandShare(held, rate, 0, 1200, hz - 1, hz + 1);
                const double above = bandShare(held, rate, 0, 1200, hz + 1, hz + 3.5);
                require(core > above, "displaced bass partial");
            }
        }
        std::cout << "{\"rate\":" << rate << ",\"treble_light_db\":" << light << ",\"treble_hard_db\":" << hard
                  << ",\"wound_tail_db\":" << color << "}\n";
        // Capture the case response below D4. A partial rail catches the
        // falling damper sooner, a latched one never hits the strings.
        auto landing = [&](int depth, bool latched) {
            q.reset();
            q.control(64, depth);
            take(q, rate / 10);
            q.noteOn(62, 76);
            take(q, rate / 50);
            double reference = level(take(q, rate * 18 / 100));
            if (latched)
                q.control(66, 127);
            take(q, rate * 62 / 100);
            q.noteOff(62);
            return bandShare(take(q, rate / 5), rate, 45, 190, 35, 180, true) - reference;
        };
        const double fall = landing(0, false), caught = landing(64, false), held = landing(0, true);
        std::cout << "{\"rate\":" << rate << ",\"fall_db\":" << fall << ",\"caught_db\":" << caught
                  << ",\"latched_db\":" << held << "}\n";
        require(fall > -37 && fall < -27 && caught < fall - 5 && caught > fall - 15 && held < caught - 8,
                "damper return or rail support");
        auto movingRail = [&](bool keyFirst, int block) {
            q.reset();
            q.noteOn(62, 76);
            take(q, rate / 5, block);
            if (keyFirst)
                q.noteOff(62);
            q.control(64, 60);
            q.noteOff(62);
            return take(q, rate / 4, block);
        };
        require(movingRail(true, 31) == movingRail(false, 256), "key/rail order, duplicate off or buffer size");
        q.control(120, 0);
        require(level(take(q, rate / 10)) < -170, "return mute");
        double knock = 0, sustain = 0;
        for (int key : {93, 96, 101, 104, 108}) {
            q.reset();
            q.noteOn(key, 102);
            auto strike = take(q, rate * 12 / 100, 37);
            knock += bandShare(strike, rate, 0, 25, 810, 1120) / 5;
            sustain += bandShare(strike, rate, 60, 120, 810, 1120) / 5;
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
