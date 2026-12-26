#include "atelier/piano.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <iostream>
#include <ranges>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace {
using Samples = std::vector<float>;
using piano::Piano;
constexpr int rate = 48000;
void require(bool ok, const char *what) {
    if (!ok)
        throw std::runtime_error(what);
}
Samples play(Piano &p, int ms, int block = 256) {
    int frames = rate / 1000 * ms;
    Samples x(2 * frames);
    for (int i = 0; i < frames; i += block)
        p.render(x.data() + 2 * i, std::min(frames - i, block));
    return x;
}
double level(const Samples &x, bool diff = false) {
    double sum = 0;
    for (size_t i = 2; i < x.size(); ++i) {
        require(std::isfinite(x[i]) && std::abs(x[i]) <= .991f, "invalid sample");
        double y = x[i] - (diff ? x[i - 2] : 0.f);
        sum += y * y;
    }
    return 10 * std::log10(sum / (x.size() - 2) + 1e-18);
}
void checkSoftContact(Piano &p) {
    // Very shallow blows can remain in contact for an appreciable part
    // of the wire period. Exercise intermediate pedal positions as well.
    for (float brightness : {.5f, .75f, 1.f}) {
        p.setParams({1, brightness, 1, 1, .6f});
        double minStep = 1.e6, maxStep = -1.e6, minAttack = 1.e6;
        for (int key = 60; key <= 72; ++key) {
            for (int soft : {0, 64, 96, 112, 127}) {
                double last = 0, onset = 0;
                for (int vel = 1; vel <= 6; ++vel) {
                    p.reset();
                    p.control(67, soft);
                    p.noteOn(key, vel);
                    auto x = play(p, 200);
                    constexpr int boundary = 2 * (rate / 50);
                    double early = 0, body = 0;
                    for (size_t i = 0; i < x.size(); ++i) {
                        require(std::isfinite(x[i]), "invalid soft strike");
                        (i < boundary ? early : body) += double(x[i]) * x[i];
                    }
                    require(early > 0 && body > 0, "silent soft strike");
                    if (vel > 1) {
                        double step = 10 * std::log10(body / last);
                        minStep = std::min(minStep, step);
                        maxStep = std::max(maxStep, step);
                        minAttack = std::min(minAttack, 10 * std::log10(early / onset));
                    }
                    last = body;
                    onset = early;
                }
            }
        }
        std::cout << "{\"brightness\":" << brightness << ",\"min_soft_step\":" << minStep
                  << ",\"max_soft_step\":" << maxStep << ",\"min_soft_attack\":" << minAttack << "}\n";
        require(minStep > 0 && minAttack > 0, "non-monotone soft velocity response");
        if (brightness == 1.f)
            require(maxStep < 2.2, "soft velocity jump");
    }
    p.setParams({});
    p.reset();
}
double release(Piano &p, int depth, int delay) {
    p.reset();
    p.noteOn(48, 79);
    p.control(64, delay < 0 ? depth : 127);
    play(p, 125);
    p.noteOff(48);
    if (delay >= 0) {
        p.control(64, 0);
        play(p, delay);
        p.control(64, depth);
    }
    play(p, 375 - std::max(delay, 0));
    return level(play(p, 250));
}
Samples sequence(Piano &p, int block, bool extra) {
    p.reset();
    Samples x;
    auto run = [&](int ms) {
        auto part = play(p, ms, block);
        x.insert(x.end(), part.begin(), part.end());
    };
    p.noteOn(44, 87);
    run(57);
    p.control(66, 127);
    p.noteOff(44);
    p.noteOn(62, 107);
    for (int value : {0, 15, 45, 84, 93, 80, 70, 58, 43, 15, 0, 75, 127}) {
        p.control(64, value);
        run(7);
        if (extra)
            p.control(64, value);
        run(8);
    }
    p.noteOff(62);
    p.control(67, 96);
    run(32);
    p.noteOn(62, 29);
    run(93);
    p.noteOff(62);
    p.control(121, 0);
    run(1100);
    return x;
}
struct Decay {
    double early, middle, late;
};
Decay termination(Piano &p, int midi, int depth) {
    p.reset();
    p.control(64, depth);
    play(p, 100);
    p.noteOn(midi, 76);
    play(p, 850);
    double held = level(play(p, 100));
    p.noteOff(midi);
    play(p, 50);
    double early = level(play(p, 100)) - held;
    play(p, 150);
    double middle = level(play(p, 100)) - held;
    play(p, 300);
    double late = level(play(p, 100)) - held;
    return {early, middle, late};
}

// Optional slow diagnostic. Check whether the velocity order survives the
// nonlinear contact, and count local decreases between adjacent pedal depths.
void sweep(Piano &p, const auto &keys) {
    constexpr int depths[]{0, 20, 30, 40, 45, 50, 55, 60, 62, 64, 66, 68, 70, 72, 76, 80, 84, 88, 92, 96, 104, 127};
    struct Window {
        double velocityStep = 180, pedalStep = 180;
        double loudestDip = -180;
        int loudestKey = 0, loudestVelocity = 0, loudestPedal = 0;
        int dips = 0;
    };
    std::array<Window, 2> windows{};
    int strikes = 0;
    for (int key : keys) {
        std::array<std::array<double, 2>, std::size(depths)> previous{};
        for (int v : {24, 50, 76, 100, 127}) {
            for (size_t i = 0; i < previous.size(); ++i) {
                p.reset();
                p.control(64, depths[i]);
                play(p, 70);
                p.noteOn(key, v);
                play(p, 170);
                p.noteOff(key);
                play(p, 70);
                double early = level(play(p, 190));
                play(p, 280);
                std::array<double, 2> values{early, level(play(p, 200))};
                for (size_t j = 0; j < windows.size(); ++j) {
                    auto &w = windows[j];
                    if (v != 24)
                        w.velocityStep = std::min(w.velocityStep, values[j] - previous[i][j]);
                    if (i) {
                        double delta = values[j] - previous[i - 1][j];
                        w.pedalStep = std::min(w.pedalStep, delta);
                        if (delta < -.5) {
                            ++w.dips;
                            double before = previous[i - 1][j];
                            if (before > w.loudestDip) {
                                w.loudestDip = before;
                                w.loudestKey = key;
                                w.loudestVelocity = v;
                                w.loudestPedal = depths[i];
                            }
                        }
                    }
                }
                previous[i] = values;
                ++strikes;
            }
        }
    }
    for (size_t j = 0; j < windows.size(); ++j) {
        auto w = windows[j];
        std::cout << "{\"strikes\":" << strikes << ",\"release_ms\":" << (j ? "[540,740]" : "[70,260]")
                  << ",\"min_velocity_step_db\":" << w.velocityStep << ",\"min_pedal_step_db\":" << w.pedalStep
                  << ",\"pedal_dips_over_0_5db\":" << w.dips;
        if (w.dips)
            std::cout << ",\"loudest_dip_before_dbfs\":" << w.loudestDip << ",\"key\":" << w.loudestKey
                      << ",\"velocity\":" << w.loudestVelocity << ",\"to_cc64\":" << w.loudestPedal;
        std::cout << "}\n";
        require(w.velocityStep > 0, "velocity inversion in released notes");
    }
}
} // namespace

int main(int argc, char **argv) try {
    Piano p(rate);
    if (argc == 2 && std::string_view(argv[1]) == "--sweep") {
        sweep(p, std::array{24, 33, 43, 48, 55, 60, 62, 69, 75, 82, 88});
        return 0;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--sweep-treble") {
        sweep(p, std::views::iota(70, 89));
        return 0;
    }
    require(argc == 1, "usage: expression_test [--sweep | --sweep-treble]");
    checkSoftContact(p);
    auto bass = termination(p, 24, 0);
    auto dry = termination(p, 55, 0);
    auto part = termination(p, 55, 64);
    auto full = termination(p, 55, 127);
    // Wide relative bounds, independent of the external study recordings.
    require(bass.middle > -21 && bass.middle < -8 && bass.late < -22 && bass.middle > dry.middle + 6,
            "wound bass damping lost its slower termination");
    require(part.early < -3 && part.middle < part.early - 3 && part.late < part.middle &&
                (part.middle - part.late) < (part.early - part.middle),
            "partial pedal failed to transition to a slower decay");
    require(part.late > dry.late + 10 && part.late < full.late - 3, "partial pedal tail outside dry/wet range");
    double prev = -180;
    for (int depth : {0, 40, 52, 60, 64, 68, 76, 84, 92, 104, 127}) {
        double tail = release(p, depth, -1);
        std::cout << "{\"cc64\":" << depth << ",\"tail_dbfs\":" << tail << "}\n";
        require(tail >= prev - .2, "deeper sustain shortened the release");
        if (depth >= 60 && depth <= 84)
            require(tail > prev + .5, "no response within half pedal");
        prev = tail;
    }
    for (int delay : {0, 20, 80, 200}) {
        double tail = release(p, 127, delay);
        std::cout << "{\"repedal_ms\":" << delay << ",\"tail_dbfs\":" << tail << "}\n";
        require(!delay || tail < prev - .5, "late repedal recreated lost energy");
        prev = tail;
    }
    for (int soft : {0, 32, 64, 96, 127}) {
        p.reset();
        p.control(67, soft);
        p.noteOn(60, 90);
        play(p, 20);
        auto attack = play(p, 180);
        double rms = level(attack);
        std::cout << "{\"cc67\":" << soft << ",\"attack_dbfs\":" << rms
                  << ",\"difference_ratio_db\":" << level(attack, true) - rms << "}\n";
        require(!soft || rms < prev, "soft pedal failed to soften C4");
        prev = rms;
    }
    auto sustained = [&](int soft) {
        p.reset();
        p.noteOn(62, 97);
        play(p, 145);
        p.control(67, soft);
        return play(p, 400);
    };
    require(sustained(127) == sustained(0), "soft pedal changed a held tone");
    for (int velocity : {1, 64, 127}) {
        auto strike = [&](float width) {
            p.reset();
            p.setParams({1, 1, 1, 1, width});
            p.noteOn(60, velocity);
            return play(p, 200);
        };
        require(strike(.6f) == strike(1.4f), "dynamics moved a fixed point");
    }
    p.setParams({});
    // With the rail fully raised the strings ring in both renders. Subtraction
    // isolates the mechanical release without measuring the note's loudness.
    auto keyReturn = [&](int velocity) {
        auto trial = [&](bool releaseKey) {
            p.reset();
            p.control(64, 127);
            p.noteOn(57, velocity);
            play(p, 500);
            if (releaseKey)
                p.noteOff(57);
            return play(p, 120);
        };
        auto diff = trial(true);
        const auto sustainedKey = trial(false);
        for (size_t i = 0; i < diff.size(); ++i)
            diff[i] -= sustainedKey[i];
        double db = level(diff);
        std::cout << "{\"velocity\":" << velocity << ",\"release_only_dbfs\":" << db << "}\n";
        return db;
    };
    double quiet = keyReturn(33), medium = keyReturn(80), loud = keyReturn(115);
    require(quiet > -115 && quiet + 3 < medium && medium + 1 < loud && loud < -88, "key return level");
    auto a = sequence(p, 256, false);
    require(a == sequence(p, 256, true), "repeated CC generated a mechanical impulse");
    auto b = sequence(p, 31, false);
    double maxError = 0;
    for (size_t i = 0; i < a.size(); ++i)
        maxError = std::max(maxError, std::abs(double(a[i]) - b[i]));
    std::cout << "{\"block_error\":" << maxError << "}\n";
    require(maxError < 1.e-7, "pedal depends on buffer length");
    require(level(play(p, 500)) < -85, "controller reset left notes ringing");
} catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 1;
}
