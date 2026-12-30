#include "atelier/piano.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
#include <utility>

namespace {
void check(bool condition, const char *what) {
    if (!condition) {
        std::fprintf(stderr, "%s\n", what);
        std::exit(1);
    }
}

void sameState(const piano::Mechanism &a, const piano::Mechanism &b,
               const piano::Diagnostics &x, const piano::Diagnostics &y) {
    check(a.frame == b.frame && a.generation == b.generation && a.sustain == b.sustain &&
          a.rail == b.rail && a.soft == b.soft && a.sostenuto == b.sostenuto, "mechanism clock or pedals");
    check(x.sampleRate == y.sampleRate && x.backend == y.backend && x.held == y.held && x.latched == y.latched &&
          x.sustain == y.sustain && x.rail == y.rail && x.sostenuto == y.sostenuto && x.soft == y.soft,
          "diagnostics changed");
    for (int i = 0; i < 88; ++i) {
        const auto &p = a.courses[i], &q = b.courses[i];
        check(p.wires == q.wires && p.held == q.held && p.latched == q.latched && p.undamped == q.undamped &&
              p.lift == q.lift && p.vibration == q.vibration && p.speed == q.speed && p.attackSoft == q.attackSoft &&
              p.firstLoad == q.firstLoad && p.elapsed == q.elapsed && p.released == q.released &&
              p.impact == q.impact && p.strike == q.strike && p.releaseVelocity == q.releaseVelocity &&
              p.returnDelay == q.returnDelay && p.seatDelay == q.seatDelay && p.repetitionGap == q.repetitionGap &&
              p.landing.closed == q.landing.closed && p.landing.off == q.landing.off,
              "course motion changed");
    }
}

void receiverMotion(int rate, piano::Backend backend) {
    using namespace piano;
    Piano observed(rate, backend), reference(rate, backend);
    Mechanism view;
    const auto &low = view.courses[48 - 21], &middle = view.courses[60 - 21], &open = view.courses[91 - 21];
    auto advance = [&](int frames) {
        std::array<float, 514> a{}, b{};
        while (frames > 0) {
            const int n = std::min(frames, 257);
            observed.render(a.data(), n);
            reference.render(b.data(), n);
            observed.inspect(view);
            check(std::memcmp(a.data(), b.data(), 2 * n * sizeof(float)) == 0, "inspection changed audio");
            for (const auto &c : view.courses)
                check(c.sympathetic >= 0 && c.sympathetic <= 1, "passive envelope out of range");
            frames -= n;
        }
    };
    int previous = -1;
    for (int depth : {0, 64, 127}) {
        for (auto *p : {&observed, &reference}) {
            p->reset();
            p->control(64, depth);
        }
        observed.inspect(view);
        for (const auto &c : view.courses)
            check(!c.sympathetic, "reset left a passive mode ringing");
        advance(rate / 10);
        for (const auto &c : view.courses)
            check(!c.sympathetic, "rail movement alone excited a receiver");
        observed.noteOn(60, 90);
        reference.noteOn(60, 90);
        advance(rate / 5);
        check(middle.sympathetic > .1f && middle.vibration > 0, "own-course passive drive missing");
        observed.noteOff(60);
        reference.noteOff(60);
        advance(3 * rate / 10);
        check(!low.strike && !low.vibration && (depth ? low.sympathetic > .2f : !low.sympathetic),
              "unstruck octave did not follow the pedal");
        const int spread = int(std::count_if(view.courses.begin(), view.courses.end(),
            [](const CourseMotion &c) { return !c.strike && c.sympathetic > .2f; }));
        check(spread > previous, "passive spread did not increase with pedal depth");
        previous = spread;
        if (!depth) {
            const float high = open.sympathetic;
            check(!open.strike && !open.vibration && high > .1f, "open receiver missing without pedal");
            advance(rate / 2);
            check(open.sympathetic > 0 && open.sympathetic < high, "open receiver did not decay naturally");
            Unison quiet;
            check(middle.strike && !observed.inspectUnison(60, quiet) && !observed.inspectUnison(91, quiet),
                  "retired or passive-only wire reported as live");
        } else {
            const float high = open.sympathetic;
            observed.stopCourse(48);
            reference.stopCourse(48);
            observed.inspect(view);
            check(!low.sympathetic && open.sympathetic == high && high > 0, "selective passive stop");
            observed.control(64, 0);
            reference.control(64, 0);
            advance(rate);
            check(!middle.sympathetic && open.sympathetic > 0, "seated and open receivers decayed alike");
        }
    }
    observed.control(120, 0);
    observed.inspect(view);
    for (const auto &c : view.courses)
        check(!c.sympathetic, "panic left a passive mode ringing");
}

void releaseMotion(int rate, piano::Backend backend) {
    using namespace piano;
    Piano p(rate, backend), q(rate, backend);
    Mechanism view, reference;
    const auto &middle = view.courses[60 - 21];
    const auto &open = view.courses[89 - 21];
    auto chord = [&](std::initializer_list<int> keys, int cc = 0) {
        for (auto *model : {&p, &q}) {
            model->reset();
            for (int k : keys)
                model->noteOn(k, 88);
            if (cc)
                model->control(cc, 127);
        }
    };
    auto advance = [&](int frames, bool split = false) {
        bool same = true;
        while (frames > 0) {
            std::array<float, 514> a{}, b{};
            const int n = std::min(frames, 257);
            p.render(a.data(), n);
            for (int at = 0; at < n;) {
                const int count = split ? std::min(n - at, at ? 31 : 1) : n;
                q.render(b.data() + 2 * at, count);
                at += count;
            }
            same &= std::memcmp(a.data(), b.data(), 2 * n * sizeof(float)) == 0;
            frames -= n;
        }
        p.inspect(view);
        q.inspect(reference);
        return same;
    };

    chord({21, 41, 60, 72, 88, 89, 108});
    advance(rate / 10);
    p.releaseKey(20, 1);
    p.releaseKey(109, 1);
    constexpr std::pair<int, int> cases[]{{21, -1}, {41, 0}, {60, 64}, {72, 65}, {88, 127}, {89, 128}, {108, 0}};
    for (auto [k, v] : cases) {
        p.releaseKey(k, v);
        q.noteOff(k);
        p.inspect(view);
        check(view.courses[k - 21].releaseVelocity == (v > 0 && v <= 127 ? v : 0), "release metadata");
    }
    check(advance(rate / 8), "neutral or invalid release changed audio");

    chord({60, 64, 88, 89});
    advance(rate / 10);
    for (auto *model : {&p, &q}) {
        model->releaseKey(60, 1);
        model->releaseKey(64, 32);
        model->releaseKey(88, 63);
        model->releaseKey(89, 1);
    }
    p.noteOff(60);
    p.releaseKey(89, 64);
    check(advance(rate / 40, true), "split guided chord or repeated note-off");
    check(!middle.held && middle.releaseVelocity == 1 && middle.lift > .8f &&
          view.courses[64 - 21].lift > .35f && view.courses[64 - 21].lift < .6f &&
          !view.courses[88 - 21].lift && open.lift == 1 && open.releaseVelocity == 1,
          "independent guided chord and first open course");
    for (auto *model : {&p, &q}) {
        model->control(64, 64);
        model->noteOn(88, 70);
        model->stopCourse(89);
    }
    check(advance(rate / 50, true) && middle.lift == view.courses.front().lift &&
          !open.releaseVelocity && !view.courses[88 - 21].releaseVelocity,
          "moving half pedal, stop, or retrigger");
    for (auto *model : {&p, &q}) {
        model->control(121, 0);
        model->control(123, 0);
    }
    check(advance(rate / 10, true) && !middle.lift && !view.courses[88 - 21].lift,
          "guided return across pedal changes or block boundaries");

    for (int cc : {0, 64, 66}) {
        chord({60}, cc);
        advance(rate / 10);
        p.releaseKey(60, 1);
        q.noteOff(60);
        if (!cc) {
            check(!advance(rate / 25) && middle.vibration > reference.courses[60 - 21].vibration &&
                  middle.lift > .5f && !reference.courses[60 - 21].lift,
                  "finger failed to sustain the active wire");
        } else {
            // No key-tail impulse at 60. Fully supported strings, case
            // and passive field must agree, including after a late pedal-up.
            check(advance(rate / 10) && middle.lift == 1, "guide changed fully supported sound");
            p.control(cc, 0);
            q.control(cc, 0);
            check(advance(rate / 10) && !middle.lift, "replayed finger motion after pedal release");
        }
    }
    // Unlatch while the key is still descending. After a short free
    // fall the damper must rejoin the finger already in flight.
    chord({60}, 66);
    advance(rate / 10);
    p.releaseKey(60, 1);
    q.releaseKey(60, 1);
    q.control(66, 0);
    advance(rate / 100);
    check(middle.lift == 1 && middle.latched, "sostenuto did not hold the damper");
    p.control(66, 0);
    advance(rate / 50);
    check(middle.lift == reference.courses[60 - 21].lift && middle.lift > .7f,
          "sostenuto lost or restarted the guide");

    chord({89});
    p.releaseKey(89, 1);
    q.noteOff(89);
    check(advance(rate / 32) && open.lift == 1, "open wire changed before key landing");
    p.noteOn(89, 88);
    q.noteOn(89, 88);
    check(advance(rate / 10) && !open.releaseVelocity, "stale landing after restrike");
    p.releaseKey(89, 1);
    p.control(120, 0);
    q.reset();
    check(advance(rate / 10) && !open.releaseVelocity && !open.strike, "panic retained return");
}

// A returned key can be held up by its lever, the rail or the latch.
// Verify the first zero in one-sample observations as well as whole blocks.
void seatTime(int rate, piano::Backend backend) {
    piano::Piano a(rate, backend), b(rate, backend);
    piano::Mechanism step, block;
    std::array<float, 512> samples{};
    for (int cc : {0, 64, 66}) {
        for (auto model : {&a, &b}) {
            model->reset();
            for (int k : {34, 60, 88, 89}) model->noteOn(k, 74);
            if (cc) model->control(cc, 64);
            for (int n = 0; n < 45; ++n) model->render(samples.data(), 256);
            model->releaseKey(34, 1);
            model->releaseKey(60, 32);
            model->control(123, 0); // 88: neutral. 89: no damper.
        }
        std::array<int, 88> closed{};
        const int drop = rate / 21 + 7;
        for (int offset = 0; offset < rate / 9;) {
            if (cc && offset == drop)
                for (auto model : {&a, &b}) model->control(cc, 0);
            const int n = std::min(233, offset < drop ? drop - offset : rate / 9 - offset);
            b.render(samples.data(), n);
            b.inspect(block);
            for (int t = 1; t <= n; ++t) {
                a.render(samples.data(), 1);
                a.inspect(step);
                for (int k : {34, 60, 88, 89}) {
                    const auto& c = step.courses[k - 21];
                    int& first = closed[k - 21];
                    if (c.lift == 0 && !first) first = offset + t;
                    check(first ? std::abs(c.seatDelay * rate - first) < .1f : c.seatDelay < 0,
                          "wrong sample for first full seating");
                    if (t == n)
                        check(c.seatDelay == block.courses[k - 21].seatDelay, "seat time depends on block size");
                }
            }
            offset += n;
        }
        check(closed[13] && closed[39] && closed[67] && !closed[68], "seating or missing damper");
        if (cc) check(closed[67] > drop, "seat ignored supporting pedal");
        a.control(64, 127);
        for (int n = 0; n < 18; ++n) a.render(samples.data(), 256);
        a.inspect(step);
        check(step.courses[39].lift > .99f && step.courses[39].seatDelay == block.courses[39].seatDelay,
              "repedalling rewrote the first closure");
        a.noteOn(60, 70);
        a.stopCourse(34);
        a.inspect(step);
        check(step.courses[39].seatDelay < 0 && step.courses[13].seatDelay < 0, "stale seating");
        const auto& t = step.courses[39].landing;
        check(t.off == 45 * 256 && t.closed == t.off + closed[39] && !step.courses[13].landing.closed,
              "previous full closing edge lost to restrike, or retained across stop");
        check(std::abs(step.courses[39].repetitionGap * rate - (step.frame - t.off)) < .1f &&
                  step.courses[13].repetitionGap == 0, "previous key-up missing or survived stop");
        a.noteOn(60, 70);
        a.inspect(step);
        check(step.courses[39].repetitionGap == 0, "overlapping note-ons invented a key-up gap");
    }
}

void run(int rate, piano::Backend backend) {
    using namespace piano;
    Piano piano(rate, backend), reference(rate, backend);
    Mechanism view, comparison;
    HammerTrace trace;
    Unison u;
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
            reference.inspect(comparison);
            check(std::memcmp(a.data(), b.data(), 2 * n * sizeof(float)) == 0, "observation altered the rendered sound");
            sameState(view, comparison, piano.diagnostics(), reference.diagnostics());
            frames -= n;
        }
    };
    piano.inspect(view);
    for (int k = 21; k <= 108; ++k) {
        const auto &key = view.courses[k - 21];
        check(key.undamped == (k >= 89) && key.lift == (k >= 89 ? 1.f : 0.f), "open register");
        check(key.wires == (k < 29 ? 1 : k < 41 ? 2 : 3), "course count");
        check(key.elapsed < 0 && key.released < 0 && key.impact < 0 && !key.vibration, "quiet start");
    }
    piano.observeContacts(true);
    note(60, 87);
    check(piano.inspectContact(60, trace) && !trace.count && trace.delay == -1 && !trace.complete,
          "pending contact");
    advance(1);
    check(piano.inspectContact(60, trace) && trace.count == 1 && trace.force[0] > 0 && !trace.complete,
          "one rendered sample");
    check(reference.inspectUnison(60, u) && u.modes == 4 && u.x[0][0] > 0 && u.v[0][0] > u.x[0][0] &&
          u.x[3][0] > u.x[0][0], "normal quadratures independent of hammer history");
    check(!reference.inspectContact(60, trace) && trace.count == 1, "off by default, failed read unchanged");
    piano.observeContacts(true);
    check(piano.inspectContact(60, trace) && trace.count == 1, "repeated enable");
    piano.observeContacts(false);
    note(64, 90);
    piano.observeContacts(true);
    advance(7);
    check(!piano.inspectContact(60, trace) && !piano.inspectContact(64, trace),
          "no partial capture when enabled in flight");
    piano.reset();
    reference.reset();
    note(60, 87);
    check(middle.elapsed == 0 && middle.held && middle.impact < 0 && middle.lift == 1, "pre-contact");
    advance(rate / 10);
    const auto original = middle.speed;
    check(view.frame == std::uint64_t(rate / 10) && std::abs(middle.elapsed - .1f) < .0001f, "sample clock");
    check(middle.strike == 1 && original > 0 && middle.impact > .09f && middle.vibration > .05f, "strike");
    check(piano.inspectUnison(60, u) && u.x[0][0] * u.v[0][2] != u.v[0][0] * u.x[0][2],
          "detuned wires lost relative phase");
    const auto sustained = middle.vibration;
    pedal(66, 127);
    note(64, 70);
    note(89, 80);
    advance(rate / 10);
    note(60, 0);
    note(64, 0);
    note(89, 0);
    check(piano.inspectContact(60, trace) && trace.complete && trace.strike == 1 && trace.count > 0,
          "release retains the most recent blow");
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
    note(62, 87);
    advance(1);
    check(piano.inspectUnison(62, u) && std::abs(u.v[0][0]) < .01f * u.v[0][1] && u.v[0][2] > 0,
          "shift missed the wrong wire");
    note(62, 0);
    check(middle.speed == original && view.soft == 1 && middle.attackSoft == 0 && middle.firstLoad == 1,
          "shift cannot change an earlier blow");
    note(60, 87);
    check(middle.speed < original && middle.strike == 2 && middle.released < 0 && middle.impact < 0,
          "una corda and retrigger");
    check(piano.inspectContact(60, trace) && trace.strike == 2 && !trace.count && !trace.complete &&
          trace.delay == -1 && !trace.peak && !trace.impulse && !trace.duration && !trace.truncated,
          "restrike clears contact before rendering");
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
    advance(rate / 25);
    for (int k = 21; k <= 108; ++k) {
        const auto &key = view.courses[k - 21];
        check(piano.inspectUnison(k, u) && u.midi == k && u.strike == key.strike && u.wires == key.wires &&
              u.modes == key.observedModes && u.modes >= 3 && u.modes <= 4 &&
              (k != 108 || u.modes == 3) && (k > 100 || u.modes == 4),
              "resolved wire and mode counts");
        float energy = 0;
        for (int n = 0; n < 4; ++n) {
            float sum = 0;
            for (int j = 0; j < 3; ++j) {
                const float x = u.x[n][j], v = u.v[n][j];
                if (j >= u.wires || n >= u.modes)
                    check(!x && !v, "unresolved mode or wire retained a value");
                sum += x * x + v * v;
            }
            if (n < 3) energy += sum / ((n + 1) * (n + 1));
        }
        const float radius = std::sqrt(energy / u.wires);
        check(std::abs(std::sqrt(radius / (.12f + radius)) - key.vibration) < 1.e-6f,
              "wire quadratures disagree with course motion");
        check(piano.inspectContact(k, trace) && trace.midi == k && trace.rate == rate &&
              trace.strike == key.strike && trace.complete && trace.count > 0 &&
              trace.count <= (rate + 124) / 125 && trace.force[0] > 0 &&
              std::abs(key.elapsed - key.impact - trace.delay) < 1.e-6f, "all-key capture");
        double sum = 0;
        float peak = 0;
        int loaded = 0;
        for (int i = 0; i < trace.count; ++i) {
            const float force = trace.force[i];
            check(force >= 0 && force <= 950, "unilateral force");
            sum += force;
            peak = std::max(peak, force);
            loaded += force > 0;
        }
        if (trace.truncated)
            check(trace.count == (rate + 124) / 125 && trace.duration * rate > loaded + .5f &&
                  trace.peak >= peak, "later contact missing");
        else
            check(std::abs(trace.duration * rate - loaded) < .001f && trace.peak == peak &&
                  std::abs(trace.impulse - sum / rate) < 1.e-7, "force statistics");
    }
    pedal(66, 127);
    check(middle.latched && !high.latched, "an open course has no damper to capture");
    piano.stopCourse(64);
    reference.stopCourse(64);
    piano.inspect(view);
    check(!other.vibration && !other.held && !other.strike && middle.held, "stop one course");
    check(!piano.inspectContact(64, trace) && piano.inspectContact(60, trace), "single stop");
    check(!piano.inspectUnison(64, u) && !u.midi && !u.x[0][0] && piano.inspectUnison(60, u), "single wire stop");
    const auto before = view.generation;
    pedal(120, 0);
    check(view.generation != before && view.frame == 0 && !middle.strike && !middle.vibration &&
          middle.impact < 0 && !middle.held && high.undamped, "panic reset");
    check(!piano.inspectContact(60, trace) && !piano.inspectContact(20, trace) && !piano.inspectContact(109, trace),
          "panic or invalid pitch");
    check(!piano.inspectUnison(60, u) && !u.modes && !u.v[0][0] && !piano.inspectUnison(20, u) &&
          !piano.inspectUnison(109, u), "panic or invalid unison");
    note(60, 1);
    note(60, 120);
    piano.render(nullptr, 0);
    check(piano.inspectContact(60, trace) && trace.strike == 2 && !trace.count, "two launches without render");
    piano.setSampleRate(rate == 48000 ? 44101 : 48000);
    check(!piano.inspectContact(60, trace), "rate change clears capture");
    piano.noteOn(21, 1);
    check(piano.inspectContact(21, trace) && trace.rate == piano.diagnostics().sampleRate && trace.strike == 1,
          "rate change keeps observer enabled");
    std::array<float, 800> samples{};
    piano.render(samples.data(), 400);
    check(piano.inspectContact(21, trace) && trace.count == (trace.rate + 124) / 125 && trace.truncated &&
          !trace.complete, "full display window before solver retirement");
}
} // namespace

int main() {
    for (auto backend : {piano::Backend::SSE2, piano::Backend::AVX2})
        if (piano::available(backend))
            for (auto rate : {44100, 48000, 88200, 96000}) {
                run(rate, backend);
                receiverMotion(rate, backend);
                releaseMotion(rate, backend);
                seatTime(rate, backend);
            }
}
