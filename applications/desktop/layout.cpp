#include "view.h"
#include <algorithm>

namespace piano::desktop {

bool accidental(int n) {
    return (0x54a & (1 << (n % 12))) != 0;
}
bool inside(Box r, float x, float y) {
    return x >= r.left && x < r.right && y >= r.top && y < r.bottom;
}
Box xywh(float x, float y, float w, float h) {
    return D2D1::RectF(x, y, x + w, y + h);
}

std::pair<int, int> rollRange(const ScoreEditor& editor) {
    // Always show middle C with three semitones of padding at each end.
    return {std::min(60, editor.lowest()) - 3, std::max(60, editor.highest()) + 3};
}

bool Layout::resize(int pixelsWide, int pixelsHigh, bool interior) {
    if (pixelsWide <= 0 || pixelsHigh <= 0) return false;
    scale = std::min(pixelsWide / 1180.f, pixelsHigh / 710.f);
    width = pixelsWide / scale;
    height = pixelsHigh / scale;
    divider = width - sidebar;
    bottom = height - 48;
    keyboard = bottom -
               (interior ? std::clamp(height * .19f, 136.f, 240.f) : std::clamp(height * .29f, 200.f, 300.f));
    rack = keyboard - 145;
    targets.clear();
    painted.trace.midi = 0;

    float keyWidth = (width - 2 * margin) / 52, heightWhite = bottom - keyboard;
    targets[Keys] = D2D1::RectF(margin, keyboard, width - margin, bottom);
    int white = 0;
    for (int i = 21; i <= 108; ++i) {
        float x = margin + white * keyWidth;
        if (accidental(i))
            keys[i] = xywh(x - keyWidth * .313f, keyboard, keyWidth * .626f, heightWhite * .615f);
        else {
            keys[i] = xywh(x, keyboard, keyWidth, heightWhite);
            ++white;
        }
    }
    return true;
}

Box Layout::progress(bool sections) const {
    if (sections) return xywh(310, rack + 39, width - margin - 310 - 264, 30);
    return xywh(477, rack + 19, width - margin - 477 - 264, 34);
}
int Layout::capacity() const {
    return std::max(1, int((divider - margin * 2) / 50.f));
}
void Layout::reveal(int noteIndex, int count) {
    if (noteIndex < firstVisible || noteIndex >= firstVisible + capacity())
        firstVisible = noteIndex - capacity() / 2;
    firstVisible = std::clamp(firstVisible, 0, std::max(0, count - capacity()));
}
int Layout::columnAt(Box b, float mx) const {
    float step = (b.right - b.left) / capacity();
    return firstVisible + std::clamp(int((mx - b.left) / step), 0, capacity() - 1);
}
int Layout::hitKey(float x, float y) const {
    for (bool black : {true, false})
        for (int n = 21; n <= 108; ++n)
            if (accidental(n) == black && inside(keys[n], x, y)) return n;
    return -1;
}
void Layout::setInterior(ViewState& ui, bool enable) {
    ui.picker.close();
    ui.tour.stop();
    ui.interior = enable;
    ui.forcePanel = false;
    ui.historyPanel = false;
    ui.unisonPanel = false;
    ui.trail.clear();
    ui.history.clear();
    ui.reference.trace.midi = painted.trace.midi = 0;
    ui.editing = ui.numberEntry = false;
    ui.digits.clear();
    // The height of the keyboard changes with the view. Ignore even the
    // transport until a repaint produces the new hit map.
    targets.clear();
}

void Layout::toggleForce(ViewState& ui) {
    if (!ui.interior || ui.dragging != None) return;
    ui.forcePanel = !ui.forcePanel;
    ui.historyPanel = false;
    ui.unisonPanel = false;
    releasePanel(ui);
}

void Layout::toggleHistory(ViewState& ui) {
    if (!ui.interior || ui.dragging != None) return;
    ui.historyPanel = !ui.historyPanel;
    ui.forcePanel = false;
    ui.unisonPanel = false;
    releasePanel(ui);
}

void Layout::toggleUnison(ViewState& ui) {
    if (!ui.interior || ui.dragging != None) return;
    ui.unisonPanel = !ui.unisonPanel;
    ui.forcePanel = ui.historyPanel = false;
    releasePanel(ui);
}

void Layout::releasePanel(ViewState& ui, bool keepTrail) {
    if (ui.history.pinned()) ui.history.clear();
    if (!keepTrail) ui.trail.clear();
    painted.trace.midi = 0;
    for (auto id : {Courses, KeepBlow, MotionPlot, HoldMotion, FirstMode, SecondMode, ThirdMode, FourthMode})
        targets.erase(id);
}

bool Layout::scrub(ViewState& ui, float x) const {
    auto plot = targets.find(MotionPlot);
    if (!ui.historyPanel || plot == targets.end()) return false;
    auto b = plot->second;
    ui.history.pin(historyEnd, (x - b.left) / (b.right - b.left));
    return ui.history.pinned();
}

void Layout::setEditing(ViewState& ui, const ScoreEditor& editor, bool enable) {
    ui.picker.close();
    ui.tour.stop();
    if (enable && ui.interior) setInterior(ui, false);
    ui.editing = enable && ui.hasSelection(editor);
    ui.numberEntry = false;
    ui.digits.clear();
    // Mouse messages can arrive before the invalidated window is repainted.
    // The roll and tone controls share space with the velocity editor.
    targets.erase(Timeline);
    targets.erase(targets.lower_bound(Reset), targets.upper_bound(Room));
    targets.erase(targets.lower_bound(Guide), targets.upper_bound(CloseSections));
    targets.erase(targets.lower_bound(EditMode), targets.end());
}
void Layout::resetSelection(ViewState& ui) {
    ui.picker.close();
    ui.trail.clear();
    ui.tour = {};
    ui.reference.trace.midi = painted.trace.midi = 0;
    ui.editing = ui.numberEntry = false;
    ui.digits.clear();
    firstVisible = ui.noteIndex = 0;
    targets.clear();
}
Control Layout::hit(float mx, float my, const ViewState& ui, const ScoreEditor& editor) const {
    if (targets.empty()) return None; // No paint for this document yet, including its progress bar.
    const bool markers = !editor.sections().empty() && !ui.editing;
    if (editor.score() && inside(progress(markers), mx, my)) return Timeline;
    for (auto& [id, rect] : targets) {
        if (!inside(rect, mx, my)) continue;
        if (id >= Rewind && id <= Wav && !editor.score()) continue;
        if (id >= Courses && id <= Follow && !ui.interior) continue;
        if (id >= Sections && id <= CloseSections && !markers) continue;
        if (id >= SectionItem && id <= CloseSections && !ui.picker.visible()) continue;
        if (id == SectionItem && ui.picker.hit(*this, int(editor.sections().size()), mx, my) < 0) continue;
        if (id == Guide && ui.tour.cues.empty()) continue;
        if (id == Courses && (!ui.boardVisible() || courseAt(mx, my) < 0)) continue;
        if (id >= FirstMode && id <= FourthMode && !ui.unisonPanel) continue;
        if (id == KeepBlow && !ui.forcePanel) continue;
        if ((id == MotionPlot || id == HoldMotion) && !ui.historyPanel) continue;
        if (id == EditMode && editor.notes().empty()) continue;
        if (id >= SaveScore && !ui.canEdit(editor)) continue;
        if ((id == Timeline || (id >= Reset && id <= Room)) && ui.editing) continue;
        return id;
    }
    return None;
}
int Layout::hitOverview(const ScoreEditor& editor, Box b, float mx, float my) const {
    const auto& roll = editor.notes();
    const auto [bottomNote, topNote] = rollRange(editor);
    float range = float(topNote - bottomNote + 1);
    double best = 1.e30;
    int index = 0;
    for (int i = 0; i < int(roll.size()); ++i) {
        const auto& n = roll[i];
        double scaleX = (b.right - b.left) / (editor.score()->duration + 4);
        double x = b.left + n.start * scaleX;
        double dx = mx - std::clamp(double(mx), x, x + n.length * scaleX);
        double dy = my - b.bottom + (b.bottom - b.top) * (n.key - bottomNote + .5f) / range;
        double d = dx * dx + dy * dy;
        if (d < best) {
            best = d;
            index = i;
        }
    }
    return index;
}

} // namespace piano::desktop
