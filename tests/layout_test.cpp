// Windows geometry only. No window, Direct2D factory or audio device.
#include "desktop/view.h"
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

void keyboard(Layout& layout, int width, int height) {
    expect(layout.resize(width, height), "valid client area");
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
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
