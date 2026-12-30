// Windows geometry only. No window, Direct2D factory or audio device.
#include "desktop/view.h"
#include "desktop/instrument.h"
#include "desktop/overhead.h"
#include "score/notation.h"
#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace {
using namespace piano;
using namespace piano::desktop;

void expect(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void unison() {
    Mechanism m;
    Unison u{};
    u.midi = 60;
    u.wires = 3;
    u.modes = 3;
    m.courses[39].strike = u.strike = 1;
    for (int i = 0; i < 3; ++i) u.v[0][i] = 1;
    u.x[1][0] = 1;
    u.x[1][1] = -1;
    u.v[2][1] = u.x[2][2] = 1;
    Interference a(&u, 0), b(&u, 1), c(&u, 2);
    expect(a.total == 3 && a.combined == 3 && a.reference == 2, "aligned wires");
    expect(b.total == 2 && b.combined == 0 && b.reference == 1 &&
           std::abs(std::abs(b.angle[0]) - 3.14159265f) < 1.e-6f, "opposite phase");
    expect(c.total == 2 && std::abs(c.combined - std::sqrt(2.f)) < 1.e-6f &&
           std::abs(c.angle[1] + 1.5707963f) < 1.e-6f && c.angle[2] == 0, "signed quarter cycle");
    expect(!Interference(nullptr, 0).active() && !Interference(&u, 3).active(), "no invented partials");
    auto quiet = u;
    for (auto& v : quiet.v[0]) v = .9f * Interference::threshold;
    const Interference silence(&quiet, 0, false);
    expect(!silence.active() && silence.total == 0 && silence.combined == 0, "consistent display floor");
    auto rotated = u;
    for (int i = 0; i < 3; ++i) {
        rotated.x[2][i] = u.v[2][i];
        rotated.v[2][i] = -u.x[2][i];
    }
    const Interference d(&rotated, 2);
    expect(d.angle[1] == c.angle[1] && d.combined == c.combined, "carrier invariance");

    ViewState ui;
    Layout layout;
    layout.setInterior(ui, true);
    layout.targets[Courses] = xywh(0, 0, 50, 50);
    layout.toggleUnison(ui);
    expect(!ui.boardVisible() && !layout.targets.count(Courses), "dismiss the board");
    auto& trail = ui.trail;
    expect(!trail.record(60, m, 48000, nullptr), "no history before pitch");
    for (int i = 0; i <= 240; ++i) {
        m.frame = i * 800;
        expect(trail.record(60, m, 48000, &u), "motion sample");
    }
    expect(trail.size() == 181 && trail.age(0) == 3 && trail.age(180) == 0 &&
           trail.at(180).total[1] == 2 && trail.at(1).combined[1] == 0, "three seconds, not paint count");
    expect(!trail.record(60, m, 48000, &u) && trail.size() == 181, "pause freezes phase history");
    ++m.generation;
    expect(trail.record(60, m, 48000, &u) && trail.size() == 1, "discard prior performance on seek");
    m.frame = 1;
    expect(trail.record(60, m, 48000, &u) && trail.size() == 1, "discard backward clock");
    m.frame += 144001;
    expect(trail.record(60, m, 48000, nullptr) && !trail.size(), "idle history expires");
    expect(trail.record(60, m, 48000, &u) && !trail.record(61, m, 48000, &u) && !trail.size(),
           "no previous pitch after focus change");
    layout.targets[SecondMode] = xywh(0, 0, 50, 50);
    layout.toggleHistory(ui);
    expect(!ui.unisonPanel && ui.historyPanel && !layout.targets.count(SecondMode), "no stale harmonic tab");
    layout.toggleUnison(ui);
    layout.toggleForce(ui);
    expect(!ui.unisonPanel && ui.forcePanel && !ui.historyPanel, "independent force view");
    layout.toggleUnison(ui);
    layout.setInterior(ui, false);
    expect(ui.boardVisible() && !ui.unisonPanel, "leave interior");
}

void keyboard(Layout& layout, int width, int height, bool inspection = false) {
    expect(layout.resize(width, height, inspection), "valid client area");
    expect(std::abs(layout.width * layout.scale - width) < .001f &&
               std::abs(layout.height * layout.scale - height) < .001f,
           "DPI transform");
    const auto area = layout.targets.at(Keys);
    expect(layout.hitKey(area.left - 1, area.top + 1) == -1 &&
               layout.hitKey(area.right + 1, area.bottom - 1) == -1,
           "outside keyboard");
    int whites = 0;
    for (int n = 21; n <= 108; ++n) {
        const auto box = layout.keys[n];
        float x = (box.left + box.right) * .5f;
        expect(layout.hitKey(x, box.top + 2) == n, "key center");
        if (accidental(n)) {
            expect(layout.hitKey(box.left + 1, box.top + 1) == n, "black key precedence");
            expect(layout.hitKey(box.left + 1, box.bottom + 1) == n - 1, "white below black key");
        } else {
            ++whites;
        }
    }
    expect(whites == 52, "white key count");
    const auto progress = layout.progress();
    ScoreEditor editor(notation::decode("n 0 C4 1 70", notation::Format::Piano));
    expect(layout.hit(progress.left, progress.top, {}, editor) == Timeline &&
               layout.hit(progress.left, progress.top, {}, {}) == None,
           "progress hit priority");
}

void wireScale() {
    using namespace overhead;
    int wires = 0;
    for (int i = 0; i < 88; ++i) {
        const auto& c = course(i);
        wires += c.wires;
        for (int j = 0; j < c.wires; ++j) {
            auto pin = c.tuningPin(j);
            expect(pin.x == c.front.x + c.offset(j) && pin.y > c.front.y, "continuous tuning run");
        }
        if (i) {
            const auto& left = course(i - 1);
            expect(c.front.x - left.front.x > 2 * hammerHalfWidth, "clearance at front bearing");
        }
        auto h = c.hitch();
        expect(h.y < c.bridge.y && c.bridge.y < c.front.y && h.x > 32 && h.x < 531, "bearing order");
        for (const auto& rib : struts) {
            expect(!rib.covers(c.bridge) && !rib.covers(h) && !rib.covers(c.front), "strut hid a bearing");
        }
        for (int k = 0; k < 87; ++k) {
            const auto& u = course(k);
            const auto& v = course(k + 1);
            if (u.wound != c.wound || v.wound != c.wound) continue;
            float dx = v.bridge.x - u.bridge.x, dy = v.bridge.y - u.bridge.y;
            float sx = h.x - u.bridge.x, sy = h.y - u.bridge.y;
            float t = std::clamp((sx * dx + sy * dy) / (dx * dx + dy * dy), 0.f, 1.f);
            expect(std::hypot(sx - t * dx, sy - t * dy) >= 8, "hitch on bridge cap");
        }
    }
    expect(wires == 236, "draw every string");
}

void interior() {
    Layout layout;
    ViewState ui;
    ScoreEditor editor(notation::decode("n 0 C4,C5 1 70", notation::Format::Piano));
    layout.resize(1180, 710);
    layout.targets[Timeline] = xywh(30, 80, 750, 200);
    layout.setInterior(ui, true);
    expect(ui.interior && layout.targets.empty(), "stale roll on entering inspection");
    keyboard(layout, 1180, 710, true);
    keyboard(layout, 840, 530, true);
    keyboard(layout, 2560, 1080, true);
    keyboard(layout, 1440, 1920, true);
    Mechanism motion;
    for (auto [width, height] : {std::pair{1180, 710}, {840, 530}, {2560, 1080}, {1440, 1920},
                                 {1680, 1000}, {1920, 1080}, {3840, 2160}}) {
        layout.resize(width, height, true);
        Box area = layout.grand();
        expect(layout.courseAt(area.left + 50, area.bottom - 30) == -1, "no stale map before repaint");
        motion.soft = 0;
        layout.mapCourses(motion, ui);
        expect(area.top > bar && area.bottom < layout.rack, "inspection stays within stage");
        expect(layout.hit(area.right - 1, area.top + 1, ui, editor) == None, "empty space above treble");
        for (int i = 0; i < 88; ++i) {
            float x = area.left + (area.right - area.left) * overhead::course(i).front.x / 560;
            float y = area.top + (area.bottom - area.top) * .89f;
            expect(layout.hit(x, y, ui, editor) == Courses && layout.courseAt(x, y) == i + 21,
                   "88 selectable courses");
        }
        motion.soft = 1;
        layout.mapCourses(motion, ui);
        for (int i = 0; i < 88; ++i) {
            float x = area.left + (area.right - area.left) * (overhead::course(i).front.x + 3.4f) / 560;
            float y = area.top + (area.bottom - area.top) * 269 / 300;
            expect(layout.hit(x, y, ui, editor) == Courses && layout.courseAt(x, y) == i + 21,
                   "shifted right edge across window sizes");
        }
        auto pixel = [&](float value) { return std::round(value * layout.scale) / layout.scale; };
        auto select = [&](overhead::Point p) {
            float x = pixel(area.left + (area.right - area.left) * p.x / overhead::boardW);
            float y = pixel(area.top + (area.bottom - area.top) * p.y / overhead::boardH);
            return layout.courseAt(x, y);
        };
        for (int i = 0; i < 88; ++i) {
            const auto& wire = overhead::course(i);
            expect(layout.dampers[i].visible == (i + 21 < firstOpen), "undamped before first packet");
            for (int j = 0; j < wire.wires; ++j)
                expect(select(wire.tuningPin(j)) == i + 21, "tuning pins switch courses");
            auto pin = wire.hitch();
            int back = select(pin);
            if (back != i + 21) {
                // The back of the tenor bridge passes under the bass.
                // A rounded pointer can land on an exposed copper wire.
                float w = area.right - area.left, h = area.bottom - area.top;
                pin.x = (pixel(area.left + w * pin.x / 560) - area.left) * 560 / w;
                pin.y = (pixel(area.top + h * pin.y / 300) - area.top) * 300 / h;
                expect(!wire.wound && back >= 21 && back < firstTriple &&
                           overhead::course(back - 21).onWire(pin), "hitch pin switched planes");
            }
        }
        for (int step : {0, 1, 2, 3}) {
            for (int i = 0; i < 88; ++i) {
                motion.courses[i].undamped = i + 21 >= firstOpen;
                motion.courses[i].lift = step == 3 ? float(i % 2) : .5f * step;
            }
            layout.mapCourses(motion, ui);
            for (int i = 0; i < 88; ++i) {
                const auto& d = layout.dampers[i];
                expect(d.visible == (i + 21 < firstOpen), "undamped treble");
                if (!d.visible) continue;
                float x = pixel(area.left + (area.right - area.left) * d.x / 560);
                float y = pixel(area.top + (area.bottom - area.top) * d.y / 300);
                expect(layout.hit(x, y, ui, editor) == Courses && layout.courseAt(x, y) == i + 21,
                       "damper selected a neighbour");
                for (int n = 0; n < i; ++n) {
                    auto left = layout.dampers[n];
                    expect(d.x - left.x >= 2 * overhead::damperHalfWidth ||
                               std::abs(d.y - left.y) >= 2 * overhead::damperHalfHeight, "overlapping dampers");
                }
            }
        }
        Box seek = layout.progress();
        expect(layout.hit(seek.left + 1, seek.top + 1, ui, editor) == Timeline, "seek while watching action");
    }
    layout.resize(1680, 1000, true);
    layout.mapCourses(motion, ui);
    auto click = [&](int x, int y) { return layout.courseAt(x / layout.scale, y / layout.scale); };
    expect(click(388, 489) == 60, "C4 right edge at full shift");
    expect(click(165, 312) == 27 && click(163, 312) == 41, "copper crossing and uncovered tenor");
    expect(click(177, 325) == 29, "one wire of a wound pair covers the nearer tenor center");
    motion.soft = 0;
    auto& c4 = motion.courses[60 - 21];
    c4.elapsed = c4.impact = .01f;
    c4.attackSoft = 1;
    expect(click(388, 489) == 60, "a new packet cannot move the previous paint's hit map");
    layout.mapCourses(motion, ui);
    expect(click(388, 466) == 60 && click(388, 489) == 61, "raised hammer keeps launch shift only at its head");
    layout.toggleForce(ui);
    expect(ui.forcePanel && !layout.targets.count(Courses) && click(388, 466) == -1,
           "old strings cannot intercept graph input");
    layout.targets[KeepBlow] = xywh(20, 110, 94, 28);
    expect(layout.hit(25, 118, ui, editor) == KeepBlow, "keep a stroke");
    layout.painted.trace.midi = ui.reference.trace.midi = 60;
    layout.toggleForce(ui);
    expect(!layout.targets.count(KeepBlow) && !layout.painted.trace.midi &&
               ui.reference.trace.midi == 60, "reference survives board inspection");
    layout.toggleForce(ui);
    layout.setEditing(ui, editor, true);
    expect(!ui.forcePanel && !ui.reference.trace.midi, "editor closes trace inspection");
    expect(!ui.interior && ui.editing && !layout.targets.count(Courses), "direct edit from inspection");
    layout.setInterior(ui, true);
    expect(!ui.editing && layout.targets.empty(), "leave editor for inspection");
    layout.toggleForce(ui);
    ui.reference.trace.midi = 46;
    layout.resetSelection(ui);
    expect(ui.forcePanel && !ui.reference.trace.midi, "new document starts without a reference");
    expect(ui.interior && layout.targets.empty(), "inspection persists on new file");
}

void traceScale() {
    HammerTrace a, b;
    a.rate = 48000;
    a.peak = 37;
    a.count = 108;
    a.force[24] = a.force[25] = 37;
    ContactScale narrow(&a, nullptr);
    expect(narrow.ms == 1 && narrow.newtons == 40 && ContactScale::peakSample(a) == 24,
           "ignore trailing zeros, first peak sets marker");
    expect(narrow.sample(a, .5f) == 24 && narrow.sample(a, -.1f) == -1 && narrow.sample(a, 1.1f) == -1,
           "snap to raw samples");
    b.rate = 44100;
    b.count = 353;
    b.truncated = true;
    b.peak = 112;
    b.force[100] = 100;
    ContactScale both(&a, &b);
    expect(both.ms == 8 && both.newtons >= b.peak && both.sample(a, .5f) == -1 &&
               both.sample(b, .5f) == 176 && both.sample(b, 1) == -1 && ContactScale::peakSample(b) < 0,
           "different rates, no invented end or peak");
    HostStats before, after;
    ViewState ui;
    ui.forcePanel = true;
    before.mechanism.frame = after.mechanism.frame = 800;
    before.mechanism.courses[39].elapsed = after.mechanism.courses[39].elapsed = .5f;
    after.contacts.focus = a;
    after.contacts.focus.midi = 60;
    expect(observeMotion(ui, after, before, true), "redraw on paused trace transfer");
    before = after;
    expect(!observeMotion(ui, after, before, true), "stable paused trace");
    after.contacts.focus.strike++;
    expect(!after.contact(60), "wrong strike number");
    after = before;
    after.mechanism.frame++;
    after.mechanism.courses[40].sympathetic = .7f;
    expect(observeMotion(ui, after, before, true), "passive course must animate even if never struck");
    ui.showResonance = false;
    expect(!observeMotion(ui, after, before, true), "hidden resonance should let display idle");
    ui.showResonance = true;
    before = after;
    expect(!observeMotion(ui, after, before, true), "passive vibration freezes on pause");
}

void followRuns() {
    for (bool song : {false, true}) {
        for (int pitches : {2, 4}) {
            // 80 ms per attack, with the UI observing every 33 ms. A slow
            // first blow takes 98 ms; its note repeats after 160 ms in a trill.
            ViewState ui;
            ui.focusKey = 48;
            ui.forcePanel = true;
            HostStats stats;
            stats.rate = 48000;
            for (int ms = 0; ms <= 264; ms += 33) {
                auto previous = stats;
                stats.mechanism.frame = (ms + 1) * 48;
                stats.lastPitch = 60 + ms / 80 % pitches;
                for (int i = 0; i < pitches && ms >= i * 80; ++i) {
                    auto& c = stats.mechanism.courses[60 + i - 21];
                    int age = ms - i * 80;
                    c.strike = 1 + age / (80 * pitches);
                    c.elapsed = c.impact = (age % (80 * pitches)) * .001f;
                    c.speed = 2;
                    c.held = c.elapsed < .06f;
                    c.released = c.held ? -1 : c.elapsed - .06f;
                }
                auto& trace = stats.contacts.recent;
                trace.midi = stats.lastPitch;
                trace.strike = stats.mechanism.courses[trace.midi - 21].strike;
                observeMotion(ui, stats, previous, song);
                int i = ui.focusKey - 21;
                auto phase = pose(stats.mechanism.courses[i], ui.launch[i]).phase;
                if (ms == 99 || ms == 198) {
                    expect(ui.focusKey == (ms == 99 ? 60 : 61) && phase == Phase::Impact,
                           "show the selected impact before following the next attack");
                    expect(!observeMotion(ui, stats, stats, song) && ui.focusKey == i + 21,
                           "paused observation cannot cut to a pending note");
                }
                if (ms == 132)
                    expect(ui.focusKey == 61 && stats.contact(ui.focusKey) == &trace,
                           "follow the next live pitch with its recent trace");
                if (ms == 231)
                    expect(ui.focusKey == (pitches == 2 ? 60 : 62), "trill follows both pitches");
            }
            ui.follow = false;
            ui.focusKey = 35;
            auto previous = stats;
            ++stats.mechanism.frame;
            observeMotion(ui, stats, previous, song);
            expect(ui.focusKey == 35, "manual selection wins during a run");
        }
    }

    ViewState ui;
    HostStats before, now;
    auto& c4 = before.mechanism.courses[60 - 21];
    c4.strike = 1;
    c4.speed = 2;
    c4.elapsed = .03f;
    c4.impact = .029f;
    now = before;
    now.lastPitch = 65;
    now.mechanism.frame = 1600;
    now.mechanism.courses[65 - 21].elapsed = .005f;
    ui.slowAction = false;
    observeMotion(ui, now, before, true);
    expect(ui.focusKey == 65, "synchronized mode follows after its first contact");
    ui.slowAction = true;
    ui.focusKey = 60;
    ++now.mechanism.courses[60 - 21].strike;
    observeMotion(ui, now, before, true);
    expect(ui.focusKey == 65, "a new same-key strike cannot extend the previous rise");
    ui.focusKey = 60;
    c4.elapsed = .15f;
    c4.impact = -1;
    now.mechanism.courses[60 - 21] = c4;
    observeMotion(ui, now, before, false);
    expect(ui.focusKey == 65, "a missed string cannot hold the view indefinitely");
}

void linkage(bool slow, bool hit) {
    // Independently reconstruct the painted points in the section's local
    // units. The artificial 10 ms contact delay exercises the live approach.
    using D2D1::Matrix3x2F;
    CourseMotion m;
    m.speed = 2;
    bool detached = false, struck = false, caught = false, raised = false, reset = false;
    for (int step = 0; step <= 2000; ++step) {
        m.elapsed = step * .00025f;
        m.held = m.elapsed < .32f;
        m.released = m.held ? -1 : m.elapsed - .32f;
        m.impact = hit && step >= 40 ? m.elapsed - .010f : -1;
        m.lift = m.held ? 1.f : 0.f;
        auto action = pose(m, {}, slow);
        auto a = actionLinks(action, m, {}, 0);
        auto key = Matrix3x2F::Rotation(a.key, {181, 196});
        auto wippen = Matrix3x2F::Rotation(a.wippen, {339, 152});
        auto hammer = Matrix3x2F::Rotation(a.hammer, {232, 99});
        auto jack = Matrix3x2F::Rotation(a.jack, {250.5f, 151}) * wippen;
        auto unkey = Matrix3x2F::Rotation(-a.key, {181, 196});
        auto unwippen = Matrix3x2F::Rotation(-a.wippen, {339, 152});
        auto unlever = Matrix3x2F::Rotation(-a.lever, {294, 126});
        auto capstan = unwippen.TransformPoint(key.TransformPoint({277, 163}));
        expect(std::abs(capstan.y - 163) < .18f, "capstan follows wippen heel");
        auto tip = jack.TransformPoint({250.5f, 124.38f});
        auto roller = hammer.TransformPoint({254, 108});
        auto toe = jack.TransformPoint({244.3f, 145});
        float gap = std::hypot(tip.x - roller.x, tip.y - roller.y) - 10.5f;
        expect(gap > -.04f && toe.y >= 139.07f, "jack clears roller and regulating button");
        if (a.jack == 0) expect(std::abs(gap) < .004f, "jack drives roller along tangent");
        if (action.phase == Phase::Rising && a.jack < -1) {
            expect(std::abs(toe.y - 139.1f) < .16f && toe.x <= 245, "toe on regulating button");
            detached |= gap > .1f && action.hammer < 1;
        }
        auto local = unlever.TransformPoint(unwippen.TransformPoint(roller));
        expect(local.y <= 113.51f, "roller above repetition lever");
        if (action.phase == Phase::Return && action.key < .95f)
            expect(std::abs(local.y - 113.5f) < .01f, "lever supports roller during reset");
        auto crown = hammer.TransformPoint({384, 51});
        expect(crown.y >= 50.999f, "crown remains below wire");
        if (action.phase == Phase::Impact) {
            expect(m.impact >= 0 && crown.y == 51 && gap > 3, "force precedes contact, jack is clear");
            struck = true;
        }
        // Sample the curved tail relative to the moving check felt.
        float nearest = 100;
        for (int i = 0; i <= 16; ++i) {
            float t = i / 16.f, s = 1 - t;
            auto bezier = [=](float a, float b, float c, float d) {
                return s * s * s * a + 3 * s * t * (s * b + t * c) + t * t * t * d;
            };
            auto p = unkey.TransformPoint(hammer.TransformPoint(
                {bezier(391, 391, 381, 380), bezier(109, 114, 116, 110)}));
            float along = std::clamp((-8 * (p.x - 396) + 22 * (p.y - 134)) / 548, 0.f, 1.f);
            nearest = std::min(nearest, std::hypot(p.x - 396 + 8 * along, p.y - 134 - 22 * along) - 2);
        }
        expect(nearest >= -.07f, "check felt compression stays small");
        if (action.phase == Phase::Checked) {
            expect(std::abs(nearest) < .08f && gap > 1, "tail caught with jack clear");
            caught = true;
        }
        if (action.phase == Phase::Return && action.key < 1) {
            raised |= action.hammer > .71f;
            reset |= a.jack == 0 && action.key > .4f;
        }
        auto pickup = unkey.TransformPoint({436, a.padBottom});
        expect(pickup.y <= 178.001f && (a.lift == 0 || pickup.y > 177.999f),
               "unpedalled damper waits for the key tail and follows it");
        expect(std::abs((171 - a.rodJoint) * 83 - (177 - a.padBottom) * 60) < .003f,
               "underlever pivot, pickup and rod collinear");
        expect(std::abs(a.rodJoint - a.feltBottom - (121 - 4 * 60.f / 83)) < .001f,
               "damper rod length remains constant");
    }
    expect(detached && struck == hit && caught && raised && reset, "complete drive, escape and repetition");
}

void damperSupports() {
    HostStats old, now;
    ViewState ui;
    constexpr int i = 60 - 21;
    auto& previous = old.mechanism.courses[i];
    auto& next = now.mechanism.courses[i];
    previous.strike = 1;
    previous.elapsed = previous.impact = .5f;
    previous.lift = 1;
    previous.held = true;
    next.strike = 2;
    next.held = true;
    next.elapsed = next.impact = 0;
    next.lift = 1;
    auto launch = [&] {
        observeMotion(ui, now, old, true);
        auto start = ui.launch[i];
        return actionLinks(pose(next, start), next, start, now.mechanism.rail);
    };
    expect(launch().lift == 1 && ui.launch[i].key < 1, "repeat retains prior key lift");
    previous.held = false;
    previous.released = .4f;
    old.mechanism.rail = 1;
    expect(launch().lift == 0, "a released sustain rail does not become key lift");
    now.mechanism.rail = .46f;
    auto half = launch();
    expect(std::abs(half.lift - .5f) < .001f &&
               std::abs(half.railTop - (175 - (177 - half.padBottom) * 37 / 83)) < .001f,
           "half pedal supports the underlever at the rail");
    next.latched = true;
    expect(launch().lift == 1, "sostenuto stays above half pedal");
    next.latched = false;
    next.undamped = true;
    expect(launch().lift == 1, "undamped course stays clear");
}

void history() {
    Layout layout;
    ViewState ui;
    ScoreEditor empty;
    layout.setInterior(ui, true);
    layout.resize(1180, 710, true);
    layout.toggleHistory(ui);
    auto& h = ui.history;
    expect(ui.historyPanel && !ui.forcePanel && h.last() < 0 && !h.pinned(), "history initially empty");
    h.pin(h.end(), .5f);
    expect(!h.pinned() && !layout.scrub(ui, 10), "no scrub when empty");
    Mechanism m;
    for (int i = 1; i <= 365; ++i) {
        m.frame = 1600 * i;
        m.courses[39].speed = i * .01f;
        if (i >= 361) {
            m.courses[39].strike = i < 364 ? 1 : 2;
            m.courses[39].impact = i == 361 ? -1.f : .015f;
        }
        ui.launch[39].residual = i * .002f;
        h.record(m, ui.launch, 48000);
    }
    expect(h.last() < 150 && h.last() >= 60 && h.at(h.last()).mechanism.frame == m.frame,
           "bounded rolling history");
    expect(h.impactBack(h.last() - 4, 39) < 0 &&
               std::abs(h.impactBack(h.last() - 3, 39) - .115) < 1.e-6 &&
               h.impactBack(h.last() - 2, 39) < 0 &&
               std::abs(h.impactBack(h.last() - 1, 39) - (.015 + 1. / 30)) < 1.e-6 &&
               h.impactBack(h.last(), 39) < 0, "mark each positive contact once at the audio time");
    layout.historyEnd = h.end();
    layout.historyEnd.frame -= 1600;
    layout.targets[MotionPlot] = xywh(75, 135, 415, 175);
    layout.targets[HoldMotion] = xywh(450, 90, 70, 30);
    expect(layout.hit(335, 150, ui, empty) == MotionPlot && layout.hit(480, 98, ui, empty) == HoldMotion,
           "motion targets");
    h.pin({300, h.end().epoch}, .8f);
    expect(!h.pinned(), "expired paint cannot select another generation");
    expect(layout.scrub(ui, 282.5f) && h.pinned() && h.at(h.last()).mechanism.frame == layout.historyEnd.frame &&
               h.at(h.selected()).mechanism.frame == 334 * 1600 &&
               h.at(h.selected()).launch[39].residual == 334 * .002f, "match painted time despite another tick");
    m.frame += 1600;
    h.record(m, ui.launch, 48000);
    expect(h.at(h.last()).mechanism.frame == layout.historyEnd.frame, "pinned observations stay put");
    h.step(1);
    expect(h.at(h.selected()).mechanism.frame == 335 * 1600, "step forward");
    expect(layout.scrub(ui, -1000) && h.secondsBack(h.selected()) == 2., "two-second limit");
    h.step(-1);
    expect(h.secondsBack(h.selected()) == 2., "no earlier steps");
    expect(layout.scrub(ui, 4000) && !h.secondsBack(h.selected()), "pin last");
    h.step(1);
    expect(h.selected() == h.last(), "no later steps");
    ++m.generation;
    m.frame = layout.historyEnd.frame;
    h.record(m, ui.launch, 48000);
    h.record(m, ui.launch, 48000);
    expect(!layout.scrub(ui, 300), "same frame in new song cannot match stale plot");
    expect(!h.pinned() && !h.last(), "load resets and pause does not fill history");
    expect(h.impactBack(0, 39) < 0, "no contact outside newly recorded range");
    m.frame += 2400;
    m.courses[39].strike++;
    m.courses[39].elapsed = .04f;
    m.courses[39].released = .01f;
    m.courses[39].releaseVelocity = 1;
    m.courses[39].returnDelay = .045f;
    h.record(m, ui.launch, 48000);
    auto flick = h.pressed(1, 39);
    expect(std::abs(flick.begin - .2f) < .0001f && std::abs(flick.end - .8f) < .0001f,
           "resolve a short note entirely between repaints");
    expect(h.pressed(1, 41).end == 0, "no false edges for an idle key");
    h.pin(h.end(), .98f);
    expect(h.selected() == 0 && h.secondsBack(h.selected()) == .05, "nonuniform clock");
    h.step(1);
    const auto& flickUp = h.at(h.selected()).mechanism.courses[39];
    expect(keyStateText(flickUp) == L"離鍵値 1" && flickUp.returnDelay == .045f,
           "release value follows the selected snapshot without extending the press");
    h.step(-1);
    expect(!h.at(h.selected()).mechanism.courses[39].returnDelay, "no release support before the tap");
    expect(h.seatedBack(1, 39) < 0, "no estimated landing for moving damper");
    m.frame = 720;
    h.record(m, ui.launch, 48000);
    expect(!h.pinned() && !h.last(), "backward frame");
    m.frame += 4799;
    m.courses[39].released = .11f;
    m.courses[39].seatDelay = .065f;
    m.courses[39].landing = {m.frame - 5280, m.frame - 2160};
    h.record(m, ui.launch, 48000);
    expect(std::abs(h.seatedBack(1, 39) - .045) < .00001, "exact damper time between paints");
    expect(std::abs(h.releaseBack(1, 39) - .11) < .00001, "separate bracket for the release");
    m.frame += 4800;
    h.record(m, ui.launch, 48000);
    m.frame += 9600;
    h.record(m, ui.launch, 48000);
    expect(!h.gapBefore(1) && h.gapBefore(2) && h.gapBefore(3), "exact 100 ms boundary");
    expect(h.seatedBack(2, 39) < 0 && h.seatedBack(3, 39) < 0, "single landing per strike");
    h.pin(h.end(), 0);
    h.record(m, ui.launch, 96000);
    expect(!h.pinned() && !h.last(), "rate change");
    auto& rapid = m.courses[39];
    rapid.held = true;
    rapid.released = -1;
    m.frame += 4800;
    h.record(m, ui.launch, 96000);
    rapid.strike++;
    rapid.elapsed = .01f;
    rapid.repetitionGap = .025f;
    m.frame += 4800;
    h.record(m, ui.launch, 96000);
    auto split = h.pressed(h.last(), 39);
    expect(std::abs(split.priorEnd - .3f) < .0001f && std::abs(split.begin - .8f) < .0001f && split.end == 1,
           "release and restrike between two held snapshots");
    rapid.strike++;
    rapid.released = .005f;
    rapid.held = false;
    m.frame += 4800;
    h.record(m, ui.launch, 96000);
    split = h.pressed(h.last(), 39);
    expect(std::abs(split.priorEnd - .3f) < .0001f && std::abs(split.begin - .8f) < .0001f &&
               std::abs(split.end - .9f) < .0001f, "release and entire next tap between paints");
    h.pin(h.end(), 1);
    layout.toggleForce(ui);
    expect(!ui.historyPanel && ui.forcePanel && h.last() < 0 && !h.pinned() &&
               layout.hit(335, 150, ui, empty) == None, "switch from frozen history");
    layout.toggleHistory(ui);
    h.record(m, ui.launch, 48000);
    layout.setInterior(ui, false);
    expect(!ui.historyPanel && !ui.forcePanel && h.last() < 0, "no persistence outside interior");
}

void fingerReturn() {
    CourseMotion m;
    expect(keyStateText(m) == L"未打鍵", "untouched key has no release value");
    for (bool slow : {false, true}) {
        const float duration = slow ? .116f : .075f;
        m.elapsed = .6f;
        m.impact = .59f;
        m.released = duration * .5f;
        m.returnDelay = 0;
        for (int velocity : {0, 64, 127}) {
            m.releaseVelocity = velocity;
            expect(pose(m, {}, slow).key == .5f, "neutral key return");
            if (!velocity) expect(keyStateText(m) == L"離鍵後", "no invented release value");
        }
        expect(keyStateText(m) == L"離鍵値 127", "a fast release is still reported");
        m.releaseVelocity = 1;
        m.returnDelay = .045f;
        expect(pose(m, {}, slow).key > .5f, "finger slows key travel");
        m.released = duration;
        auto partial = pose(m, {}, slow);
        expect(partial.phase == Phase::Return && partial.key > 0 && partial.key < .5f,
               "jack reset before finger finishes");
        m.lift = .83f;
        expect(actionLinks(partial, m, {}, 0).lift == m.lift, "do not apply finger support twice");
        m.lift = 0;
        m.released = .2f;
        expect(pose(m, {}, slow).phase == Phase::Rest, "finger eventually clears");
    }

    // An early release on a missed blow is still moving near the end
    // of the slow animation, even without wire or damper motion.
    HostStats old, now;
    ViewState ui;
    m.strike = 1;
    m.impact = -1;
    m.elapsed = .44f;
    m.released = .43f;
    old.mechanism.courses[39] = m;
    now = old;
    ++now.mechanism.frame;
    auto& key = now.mechanism.courses[39];
    key.elapsed += .01f;
    key.released += .01f;
    auto from = pose(m);
    expect(from.phase == Phase::Return && from.key > pose(key).key && from.hammer < 1 &&
               observeMotion(ui, now, old, false), "silent slow return still repaints");
    key = {};
    key.strike = 2;
    key.held = true;
    key.elapsed = 0;
    observeMotion(ui, now, old, false);
    auto repeat = pose(key, ui.launch[39]);
    expect(repeat.key == from.key && repeat.hammer == from.hammer && keyStateText(key) == L"押鍵中",
           "restrike resumes the partial return without inheriting its release value");
}

void movement() {
    CourseMotion m;
    expect(pose(m).phase == Phase::Rest, "untouched action");
    m.held = true;
    m.speed = 2;
    m.elapsed = .05f;
    auto rise = pose(m);
    expect(rise.phase == Phase::Rising && rise.key > 0 && rise.hammer > 0 && rise.hammer < 1,
           "free travel before impact");
    m.elapsed = .003f;
    expect(pose(m, {}, false).phase == Phase::Rising, "synchronized travel before force");
    m.impact = 0;
    expect(pose(m, {}, false).phase == Phase::Impact && pose(m).phase == Phase::Rising,
           "slow approach does not delay live contact");
    m.elapsed = .062f;
    m.impact = .059f;
    expect(pose(m, {}, false).phase == Phase::Rebound, "first live rebound");
    m.impact = -1;
    m.elapsed = .115f;
    expect(pose(m).hammer < 1 && pose(m).phase != Phase::Impact, "no inferred contact");
    m.impact = .114f;
    expect(pose(m).hammer == 1 && pose(m).phase == Phase::Impact, "actual impact");
    m.elapsed = .20f;
    expect(pose(m).phase == Phase::Rebound && pose(m).hammer < 1, "rebound");
    m.elapsed = .4f;
    auto held = pose(m);
    expect(held.phase == Phase::Checked && held.key == 1 && held.hammer < 1, "checked head");
    m.held = false;
    m.released = .06f;
    auto partial = pose(m);
    expect(partial.phase == Phase::Return && partial.hammer < held.hammer, "partial release");
    m.released = .18f;
    expect(pose(m).phase == Phase::Rest, "full release");
    m.elapsed = 0;
    m.held = true;
    m.released = -1;
    auto repeated = pose(m, {partial.key, partial.hammer});
    expect(repeated.hammer == partial.hammer && repeated.key == partial.key, "repeat from part return");
    m.elapsed = .055f;
    expect(pose(m, {partial.key, partial.hammer}).phase == Phase::Impact, "shortened repeat");
    m.wires = 3;
    m.attackSoft = 0;
    m.firstLoad = 1;
    expect(hammerShift(m, Phase::Impact, 1).position == 0 &&
           hammerShift(m, Phase::Impact, 1).firstLoad == 1, "shift after a strike");
    m.attackSoft = 1;
    m.firstLoad = 0;
    expect(hammerShift(m, Phase::Rising, 0).firstLoad == 0 &&
           hammerShift(m, Phase::Checked, 0).firstLoad == 1, "restore shifted launch then follow rail");
    for (int wires : {1, 2, 3}) {
        m.wires = wires;
        for (int cc = 0; cc < 128; ++cc) {
            float load = hammerShift(m, Phase::Rest, cc / 127.f).firstLoad;
            expect(((cc == 127 && wires > 1) ? load == 0 : load > 0) && load <= 1, "partial shift");
        }
    }

    ViewState ui;
    HostStats old, now;
    now.mechanism.soft = 1;
    expect(observeMotion(ui, now, old, false), "silent shift repaints the action");
    constexpr auto index = 60 - 21;
    old.mechanism.courses[index] = m;
    old.mechanism.courses[index].elapsed = .25f;
    old.mechanism.courses[index].strike = 1;
    now.mechanism.courses[index] = m;
    now.mechanism.courses[index].strike = 2;
    observeMotion(ui, now, old, true);
    expect(pose(now.mechanism.courses[index], ui.launch[index]).phase == Phase::Impact, "second contact");
    old = now;
    ++now.transport;
    now.mechanism.courses[index].elapsed = .085f;
    observeMotion(ui, now, old, false);
    expect(pose(now.mechanism.courses[index], ui.launch[index]).phase == Phase::Impact,
           "pause does not rewind a live hammer");
    old = now;
    now.mechanism.courses[index].elapsed = .118f;
    observeMotion(ui, now, old, false);
    expect(pose(now.mechanism.courses[index], ui.launch[index]).phase == Phase::Rebound,
           "same stroke cannot hit twice across halt");
    now.mechanism.courses[index].vibration = .5f;
    old = now;
    expect(!observeMotion(ui, now, old, false), "frozen string does not schedule continuous repaints");
    ++now.mechanism.frame;
    expect(observeMotion(ui, now, old, false), "hand-played string repaints with the engine clock");
    old = now;
    ++now.mechanism.generation;
    observeMotion(ui, now, old, false);
    expect(!ui.launch[index].hammer, "device reset clears motion");
}

void editing(Layout& layout) {
    layout.resize(1180, 710);
    expect(layout.capacity() == 16, "default lane capacity");
    layout.reveal(40, 41);
    expect(layout.firstVisible == 25, "reveal final note");
    const Box b = xywh(32, 100, 800, 100);
    expect(layout.columnAt(b, 32) == 25 && layout.columnAt(b, 82) == 26 && layout.columnAt(b, 832) == 40,
           "adjacent attack columns");
    layout.reveal(0, 2);
    expect(layout.firstVisible == 0, "short piece after scroll");
    ScoreEditor editor(notation::decode("n 0 C4,C5 1 70", notation::Format::Piano));
    expect(layout.hitOverview(editor, b, 40, 115) == 1 && layout.hitOverview(editor, b, 40, 185) == 0,
           "select simultaneous attacks by height");
    ViewState ui;
    layout.setEditing(ui, editor, true);
    layout.targets[Lane] = b;
    expect(layout.hit(32, 100, ui, editor) == Lane && layout.hit(832, 100, ui, editor) == None,
           "half-open bounds");
    expect(!layout.resize(0, 0) && layout.targets.count(Lane), "minimized view");
    expect(layout.resize(1680, 1050) && !layout.targets.count(Lane), "stale hit target after resize");
}

void transitions() {
    Layout layout;
    ViewState ui;
    const auto chord = notation::decode("n 0 C4,C5 1 70", notation::Format::Piano);
    auto empty = chord;
    empty.events.clear(); // A document without selectable attacks.
    const ScoreEditor noNotes(empty);
    const auto target = xywh(20, 20, 60, 60);
    for (auto id : {SaveScore, Undo, Redo, Overview, Lane, NoteSlider, NoteValue, PreviousNote, NextNote,
                    Preview, PlaySelection}) {
        ScoreEditor editor(chord);
        auto hit = [&] { return layout.hit(40, 40, ui, editor); };
        layout.resize(1180, 710);
        layout.targets[Timeline] = target;
        layout.targets[Gain] = target;
        ui.noteIndex = 1;
        layout.setEditing(ui, editor, true);
        expect(hit() == None && !layout.targets.count(Timeline) && !layout.targets.count(Gain),
               "old roll and tone controls before repaint");
        layout.targets[id] = target;
        expect(hit() == id, "valid edit target");
        expect(layout.hit(40, 40, ui, {}) == None && layout.hit(40, 40, ui, noNotes) == None,
               "stale edit target without notes");
        ui.noteIndex = 2;
        expect(hit() == None, "expired selection");
        ui.noteIndex = 1;
        layout.setEditing(ui, editor, false);
        expect(hit() == None && !layout.targets.count(id), "leave edit mode before repaint");
        layout.targets[id] = target;
        expect(hit() == None, "edit mode required");
        layout.setEditing(ui, editor, true);
        expect(hit() == None, "re-enter before repaint");
        layout.targets[id] = target;
        layout.firstVisible = 1;
        ui.numberEntry = true;
        ui.digits = L"92";
        editor = {};
        layout.resetSelection(ui);
        expect(hit() == None && !ui.editing && !ui.numberEntry && ui.digits.empty() && !ui.noteIndex &&
                   !layout.firstVisible && layout.targets.empty(),
               "close before repaint");
        layout.setEditing(ui, noNotes, true);
        expect(!ui.editing, "cannot edit an empty document");

        editor = ScoreEditor(chord);
        layout.resize(1180, 710);
        layout.setEditing(ui, editor, true);
        layout.targets[id] = target;
        editor = ScoreEditor(notation::decode("n 0 D4 1 80", notation::Format::Piano));
        layout.resetSelection(ui);
        layout.setEditing(ui, editor, true); // shortcut before the next paint
        const auto progress = layout.progress();
        expect(hit() == None && layout.hit(progress.left, progress.top, ui, editor) == None,
               "replacement cannot inherit previous song targets");
        layout.resize(1180, 710);
        layout.targets[id] = target;
        expect(hit() == id && layout.hit(progress.left, progress.top, ui, editor) == Timeline,
               "new song after repaint");
    }
}
} // namespace

int main() {
    try {
        Layout layout;
        keyboard(layout, 1180, 710);
        keyboard(layout, 840, 530);
        keyboard(layout, 2560, 1080);
        keyboard(layout, 1440, 1920);
        editing(layout);
        transitions();
        wireScale();
        interior();
        traceScale();
        history();
        unison();
        followRuns();
        for (bool slow : {false, true})
            for (bool hit : {false, true})
                linkage(slow, hit);
        damperSupports();
        fingerReturn();
        Mechanism piano;
        piano.sostenuto = piano.rail = 1;
        for (auto& c : piano.courses) c.lift = 1;
        piano.courses[83 - 21].held = true;
        expect(!capturedDampers(piano), "pedal depth and open dampers alone do not imply capture");
        for (int key : {48, 52, 55}) piano.courses[key - 21].latched = true;
        piano.courses[48 - 21].held = true;
        expect(capturedDampers(piano) == 3, "count the actual latches including a restruck key");
        movement();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
