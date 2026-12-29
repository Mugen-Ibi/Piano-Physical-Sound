// Windows geometry only. No window, Direct2D factory or audio device.
#include "desktop/view.h"
#include "desktop/instrument.h"
#include "score/notation.h"
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace {
using namespace piano;
using namespace piano::desktop;

void expect(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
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
    for (auto [width, height] : {std::pair{1180, 710}, {840, 530}, {2560, 1080}, {1440, 1920}, {1680, 1000}}) {
        layout.resize(width, height, true);
        Box area = layout.grand();
        expect(layout.courseAt(area.left + 50, area.bottom - 30) == -1, "no stale map before repaint");
        motion.soft = 0;
        layout.mapCourses(motion, ui);
        expect(area.top > bar && area.bottom < layout.rack, "inspection stays within stage");
        expect(layout.hit(area.right - 1, area.top + 1, ui, editor) == None, "empty space above treble");
        for (int i = 0; i < 88; ++i) {
            float x = area.left + (area.right - area.left) * (34 + i * 490.f / 87) / 560;
            float y = area.top + (area.bottom - area.top) * .89f;
            expect(layout.hit(x, y, ui, editor) == Courses && layout.courseAt(x, y) == i + 21,
                   "88 selectable courses");
        }
        motion.soft = 1;
        layout.mapCourses(motion, ui);
        for (int i = 0; i < 88; ++i) {
            float x = area.left + (area.right - area.left) * (34 + i * 490.f / 87 + 3.4f) / 560;
            float y = area.top + (area.bottom - area.top) * 269 / 300;
            expect(layout.hit(x, y, ui, editor) == Courses && layout.courseAt(x, y) == i + 21,
                   "shifted right edge across window sizes");
        }
        Box seek = layout.progress();
        expect(layout.hit(seek.left + 1, seek.top + 1, ui, editor) == Timeline, "seek while watching action");
    }
    layout.resize(1680, 1000, true);
    layout.mapCourses(motion, ui);
    auto click = [&](int x, int y) { return layout.courseAt(x / layout.scale, y / layout.scale); };
    expect(click(379, 488) == 60, "C4 right edge at full shift");
    expect(click(162, 330) == 27 && click(159, 330) == 41, "copper crossing and uncovered tenor");
    expect(click(205, 270) == 29, "left wire of a wound pair covers the nearer tenor center");
    motion.soft = 0;
    auto& c4 = motion.courses[60 - 21];
    c4.elapsed = c4.impact = .01f;
    c4.attackSoft = 1;
    expect(click(379, 488) == 60, "a new packet cannot move the previous paint's hit map");
    layout.mapCourses(motion, ui);
    expect(click(379, 465) == 60 && click(379, 488) == 61, "raised hammer keeps launch shift only at its head");
    layout.toggleForce(ui);
    expect(ui.forcePanel && !layout.targets.count(Courses) && click(379, 465) == -1,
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
        interior();
        traceScale();
        followRuns();
        movement();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
