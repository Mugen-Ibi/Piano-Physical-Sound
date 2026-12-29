#include "atelier/piano.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace {
void check(bool condition, const char *what) {
    if (!condition) {
        std::fprintf(stderr, "%s\n", what);
        std::exit(1);
    }
}

void run(int rate, piano::Backend backend) {
    using namespace piano;
    Piano piano(rate, backend), reference(rate, backend);
    Mechanism view;
    auto &middle = view.courses[60 - 21];
    auto &other = view.courses[64 - 21];
    auto &high = view.courses[89 - 21];
    auto note = [&](int k, int v) {
        piano.noteOn(k, v);
        reference.noteOn(k, v);
        piano.inspect(view);
    };
    auto pedal = [&](int cc, int value) {
        piano.control(cc, value);
        reference.control(cc, value);
        piano.inspect(view);
    };
    auto advance = [&](int frames) {
        std::array<float, 514> a{}, b{};
        while (frames > 0) {
            const auto n = std::min(257, frames);
            piano.render(a.data(), n);
            reference.render(b.data(), n);
            piano.inspect(view);
            check(a == b, "observation altered the rendered sound");
            frames -= n;
        }
    };
    piano.inspect(view);
    for (int k = 21; k <= 108; ++k) {
        const auto &key = view.courses[k - 21];
        check(key.undamped == (k >= 89) && key.lift == (k >= 89), "open register");
        check(key.wires == (k < 29 ? 1 : k < 41 ? 2 : 3), "course count");
        check(key.elapsed < 0 && key.released < 0 && key.impact < 0 && !key.vibration, "quiet start");
    }
    note(60, 87);
    check(middle.elapsed == 0 && middle.held && middle.impact < 0 && middle.lift == 1, "pre-contact");
    advance(rate / 10);
    const auto original = middle.speed;
    check(view.frame == std::uint64_t(rate / 10) && std::abs(middle.elapsed - .1f) < .0001f, "sample clock");
    check(middle.strike == 1 && original > 0 && middle.impact > .09f && middle.vibration > .05f, "strike");
    const auto sustained = middle.vibration;
    pedal(66, 127);
    note(64, 70);
    note(89, 80);
    advance(rate / 10);
    note(60, 0);
    note(64, 0);
    note(89, 0);
    check(middle.released == 0 && !middle.held && middle.latched && !other.latched, "selective capture");
    advance(rate / 120);
    check(middle.lift == 1 && other.lift > 0 && other.lift < 1 && high.lift == 1, "free fall");
    advance(rate / 10);
    check(middle.lift == 1 && other.lift == 0, "damper seated");
    pedal(66, 0);
    pedal(64, 64);
    check(view.rail == 0 && view.sustain > .5f && !middle.latched, "target before motion");
    advance(rate / 10);
    check(view.rail == view.sustain && middle.lift > .5f && middle.lift < .8f && middle.lift == other.lift,
          "settled half pedal");
    pedal(67, 127);
    check(middle.speed == original && view.soft == 1 && middle.attackSoft == 0 && middle.firstLoad == 1,
          "shift cannot change an earlier blow");
    note(60, 87);
    check(middle.speed < original && middle.strike == 2 && middle.released < 0 && middle.impact < 0,
          "una corda and retrigger");
    advance(rate / 8);
    pedal(121, 0);
    check(middle.firstLoad == 0 && middle.attackSoft == 1 && !view.soft, "last blow remains shifted");
    pedal(123, 0);
    check(!middle.held && middle.released == 0 && view.soft == 0, "all notes off");
    advance(rate / 2);
    check(middle.lift == 0 && middle.vibration < sustained * .1f, "felt stops wire");
    for (int value : {49, 64, 126, 127}) {
        pedal(67, value);
        for (int key : {21, 32, 60}) {
            note(key, 82);
            const auto &string = view.courses[key - 21];
            check(std::abs(string.attackSoft - value / 127.f) < 1.e-5f, "shift at launch");
            check(key == 21 ? string.firstLoad == 1
                            : value == 127 ? string.firstLoad == 0
                                           : string.firstLoad > 0 && string.firstLoad < 1,
                  "partial shift keeps contact");
            if (key == 60 && value == 64)
                check(std::abs(string.firstLoad - .714f) < .002f, "trichord first wire");
            advance(rate / 40);
            note(key, 0);
        }
    }
    pedal(67, 0);
    for (int k = 21; k <= 108; ++k)
        note(k, 1 + (k * 47) % 127);
    advance(rate / 50);
    for (const auto &key : view.courses)
        check(key.held && key.impact >= 0 && key.vibration > 0 && key.vibration <= 1, "all-key observation");
    pedal(66, 127);
    check(middle.latched && !high.latched, "an open course has no damper to capture");
    piano.stopCourse(64);
    piano.inspect(view);
    check(!other.vibration && !other.held && !other.strike && middle.held, "stop one course");
    const auto before = view.generation;
    pedal(120, 0);
    check(view.generation != before && view.frame == 0 && !middle.strike && !middle.vibration &&
          middle.impact < 0 && !middle.held && high.undamped, "panic reset");
}
} // namespace

int main() {
    for (auto backend : {piano::Backend::SSE2, piano::Backend::AVX2})
        if (piano::available(backend))
            for (auto rate : {44100, 48000, 96000})
                run(rate, backend);
}
