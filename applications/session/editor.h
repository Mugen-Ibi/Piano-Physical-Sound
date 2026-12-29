#pragma once

#include "score/score.h"

namespace piano {

// Control thread only. Notes are indexed by attack order, not by event
// number. Pedals and releases remain in the immutable playback snapshots.
class ScoreEditor {
  public:
    struct NoteBar {
        double start, length;
        int key, velocity, saved;
        std::size_t event;
    };

    ScoreEditor() = default;
    explicit ScoreEditor(Score loaded);
    const Score* score() const { return current.get(); }
    std::shared_ptr<const Score> snapshot() const { return current; }
    const std::vector<NoteBar>& notes() const { return roll; }
    const std::vector<SectionMark>& sections() const { return marks; }
    int sectionAt(double seconds) const; // last start at or before this time, or -1
    int lowest() const { return low; }
    int highest() const { return high; }
    int closestAttack(double seconds) const;

    bool dirty() const { return changed != 0; }
    bool canUndo() const { return cursor > 0; }
    bool canRedo() const { return cursor < history.size(); }
    void editVelocity(int index, int value);
    int undo(); // return index of affected note, or -1 if history is exhausted
    int redo();

    // Use only the snapshot successfully saved for this document. The editor
    // may already have moved ahead while the file was being written.
    void markSaved(const Score& saved);

  private:
    struct Change {
        int index, before, after;
    };
    void apply(int index, int value);

    std::shared_ptr<Score> current;
    std::vector<NoteBar> roll;
    std::vector<SectionMark> marks;
    std::vector<Change> history;
    std::size_t cursor{};
    int changed{}, low = 108, high = 21;
};
} // namespace piano
