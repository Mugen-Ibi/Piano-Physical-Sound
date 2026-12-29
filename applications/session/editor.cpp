#include "editor.h"
#include <algorithm>
#include <array>
#include <stdexcept>
#include <utility>

namespace piano {

ScoreEditor::ScoreEditor(Score loaded) : current(std::make_shared<Score>(std::move(loaded))) {
    if (!current->notation) throw std::invalid_argument("Expected a loaded score");
    marks = sectionMarks(*current);
    std::array<size_t, 128> active{};
    for (size_t i = 0; i < current->events.size(); ++i) {
        const auto& e = current->events[i];
        if (e.type == 1) {
            low = std::min(low, e.a);
            high = std::max(high, e.a);
            roll.push_back({e.seconds, 0., e.a, e.b, e.b, i});
            active.at(e.a) = roll.size();
        } else if (e.type == 0 && active.at(e.a)) {
            auto& n = roll[active[e.a] - 1];
            n.length = e.seconds - n.start;
            active[e.a] = 0;
        }
    }
}

int ScoreEditor::sectionAt(double seconds) const {
    const auto next = std::upper_bound(marks.begin(), marks.end(), seconds,
                                       [](double t, const SectionMark& mark) { return t < mark.seconds; });
    return int(next - marks.begin()) - 1;
}

int ScoreEditor::closestAttack(double seconds) const {
    if (roll.empty()) return -1;
    auto it = std::lower_bound(roll.begin(), roll.end(), seconds,
                               [](const NoteBar& n, double t) { return n.start < t; });
    if (it != roll.begin() && (it == roll.end() || seconds - it[-1].start < it->start - seconds))
        --it;
    return int(it - roll.begin());
}

void ScoreEditor::apply(int index, int value) {
    auto& n = roll.at(index);
    // Playback or export may still read this version. Detach on first write
    // only. setNoteVelocity also detaches shared notation on demand.
    if (current.use_count() > 1) current = std::make_shared<Score>(*current);
    setNoteVelocity(*current, n.event, value);
    changed += (value != n.saved) - (n.velocity != n.saved);
    n.velocity = value;
}

void ScoreEditor::editVelocity(int index, int value) {
    const auto old = roll.at(index).velocity;
    value = std::clamp(value, 1, 127);
    if (old == value) return;
    // Secure space before changing the document. Keep any redo branch until
    // the new value has been applied successfully.
    if (cursor == history.capacity()) history.reserve(2 * cursor + 1);
    apply(index, value);
    history.resize(cursor);
    history.push_back({index, old, value});
    ++cursor;
}

int ScoreEditor::undo() {
    if (!canUndo()) return -1;
    const auto& item = history[cursor - 1];
    apply(item.index, item.before);
    --cursor;
    return item.index;
}

int ScoreEditor::redo() {
    if (!canRedo()) return -1;
    const auto& item = history[cursor];
    apply(item.index, item.after);
    ++cursor;
    return item.index;
}

void ScoreEditor::markSaved(const Score& saved) {
    if (!current || saved.events.size() != current->events.size())
        throw std::invalid_argument("Saved score does not match the document");
    changed = 0;
    for (auto& n : roll) {
        n.saved = saved.events[n.event].b;
        changed += n.velocity != n.saved;
    }
}

} // namespace piano
