#include "session/editor.h"
#include "session/performance.h"
#include "score/notation.h"
#include <iostream>
#include <limits>
#include <stdexcept>
#include <type_traits>

namespace {
using namespace piano;

void expect(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

void editing() {
    ScoreEditor empty;
    expect(!empty.score() && empty.undo() == -1 && empty.redo() == -1 &&
               empty.closestAttack(0) == -1, "empty document");

    ScoreEditor editor(notation::decode("pedal 0 20\nn 0 C4,E4 1 50,60\nn 2 A3 2 70",
                                       notation::Format::Piano));
    expect(editor.notes().size() == 3 && editor.notes()[1].event == 2 &&
               editor.notes()[2].length == 1. && editor.lowest() == 57 && editor.highest() == 64,
           "attack indices or extents");
    expect(editor.closestAttack(0.) == 0 && editor.closestAttack(.5) == 2 &&
               editor.closestAttack(99.) == 2, "selection at chord, tie and end");
    const auto playing = editor.snapshot();
    editor.editVelocity(0, 50);
    expect(!editor.dirty() && !editor.canUndo() && editor.score() == playing.get(), "no-op edit");
    editor.editVelocity(0, 80);
    expect(editor.dirty() && editor.score() != playing.get() && playing->events[1].b == 50 &&
               editor.score()->events[1].b == 80, "snapshot detached on edit");
    const auto* detached = editor.score();
    editor.editVelocity(1, 1000);
    expect(detached == editor.score() && editor.notes()[1].velocity == 127, "unshared edit");
    const auto saving = editor.snapshot();
    editor.editVelocity(1, 100);
    editor.markSaved(*saving);
    expect(editor.dirty() && editor.notes()[1].saved == 127 && editor.notes()[1].velocity == 100,
           "later change survived save completion");
    expect(editor.undo() == 1 && !editor.dirty() && editor.canRedo(), "undo to saved state");
    expect(editor.redo() == 1 && editor.dirty(), "redo after save");
    editor.undo();
    editor.editVelocity(2, -20);
    expect(!editor.canRedo() && editor.notes()[2].velocity == 1, "branch after undo");
    expect(editor.undo() == 2 && !editor.dirty() && editor.undo() == 1 && editor.dirty(),
           "saved baseline independent of history cursor");
    expect(notation::encodeText(*playing).find("50,60") != std::string::npos &&
               notation::encodeText(*saving).find("80,127") != std::string::npos, "notation version isolation");
}

void sections() {
    ScoreEditor empty;
    expect(empty.sections().empty() && empty.sectionAt(0) == -1, "empty editor has no section");
    ScoreEditor unmarked(notation::decode("n 0 C4 1 60", notation::Format::Piano));
    expect(unmarked.sections().empty() && unmarked.sectionAt(1.) == -1, "unmarked score");

    ScoreEditor editor(notation::decode("section 2 B\nsection 1 A\nsection 2 C\nn 0 C4 4 60",
                                        notation::Format::Piano));
    const auto& marks = editor.sections();
    expect(marks.size() == 3 && marks[0].label == "A" && marks[1].label == "B" && marks[2].label == "C",
           "cached marker order");
    expect(editor.sectionAt(.49) == -1 && editor.sectionAt(.5) == 0 && editor.sectionAt(.99) == 0 &&
               editor.sectionAt(1.) == 2 && editor.sectionAt(2.) == 2 && editor.sectionAt(6.) == 2,
           "before, at, between, tied starts, end and tail");
    const auto playing = editor.snapshot();
    const auto* cached = marks.data();
    editor.editVelocity(0, 80);
    expect(editor.score() != playing.get() && editor.sections().data() == cached &&
               editor.sectionAt(1.) == 2 && marks[2].label == "C", "markers after detaching a score");
    expect(editor.undo() == 0 && editor.redo() == 0 && editor.sections().data() == cached &&
               editor.sectionAt(.5) == 0, "velocity history preserves markers");
}

void playback() {
    static_assert(std::is_trivially_copyable_v<PlaybackStart>);
    Score score;
    score.duration = 2.;
    score.events = {{0, 2, 67, 42}, {0, 1, 60, 64}, {.25, 2, 66, 64},
                    {.5, 2, 67, 0}, {.5, 1, 65, 90}, {.75, 2, 66, 90},
                    {1, 0, 60, 0}, {1.5, 2, 66, 0}, {2, 0, 65, 0}};
    expect(preparePlayback(score, 0.).index == 0, "events at zero already consumed");
    const auto state = preparePlayback(score, 1.);
    expect(state.score == &score && state.index == 6 && state.offset == 1. &&
               state.keys[60] == 64 && state.keys[65] == 90, "offset boundary");
    expect(state.cc[66] == 90 && state.captured[60] && !state.captured[65] &&
               state.attackSoft[60] == 42 && state.attackSoft[65] == 0, "sostenuto edge or strike depth");
    const auto released = preparePlayback(score, 1.75);
    expect(!released.keys[60] && !released.captured[60] && released.keys[65], "pedal release");
    expect(preparePlayback(score, 6.).index == score.events.size(), "four-second tail");
    for (double invalid : {-1., 6.1, std::numeric_limits<double>::quiet_NaN()}) {
        try {
            preparePlayback(score, invalid);
        } catch (const std::runtime_error&) {
            continue;
        }
        throw std::runtime_error("accepted invalid position");
    }
}

void controls() {
    PedalInput p{25, 80};
    p.half = p.softKey = p.sostenutoKey = true;
    expect(p.damper() == 64 && p.soft() == 127 && p.sostenuto() == 127, "held overrides");
    p.space = true;
    expect(p.damper() == 127, "damper priority");
    p.space = p.half = p.softKey = p.sostenutoKey = false;
    expect(p.damper() == 25 && p.soft() == 80 && p.sostenuto() == 0, "latches restored");
    expect(touchVelocity(80, 0, false) == 1 && touchVelocity(80, .5f, false) == 80 &&
               touchVelocity(80, .5f, true) == 92 && touchVelocity(80, 1, true) == 127,
           "key depth, accent and clamp");
}
} // namespace

int main() {
    try {
        editing();
        sections();
        playback();
        controls();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
