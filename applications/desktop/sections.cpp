#include "sections.h"
#include "view.h"
#include <algorithm>

namespace piano::desktop {
namespace {
constexpr int columns = 3;
constexpr float gap = 6, top = bar + 54;

int capacity(const Layout& layout) {
    const float height = layout.rack - 12 - top;
    const int rows = std::max(1, int((height + gap) / 50.f + .5f));
    return columns * rows;
}
} // namespace

std::wstring displayLabel(const std::string& label) {
    auto text = wide(label);
    for (auto& c : text)
        if (c < L' ' || c == L'\x85' || c == L'\u2028' || c == L'\u2029') c = L' ';
    return text;
}

void SectionPicker::open(int current, int total) {
    selected = total > 0 ? std::clamp(current, 0, total - 1) : -1;
}

int SectionPicker::page(const Layout& layout) const {
    return visible() ? selected / capacity(layout) : 0;
}

int SectionPicker::pageCount(const Layout& layout, int total) const {
    return total > 0 ? 1 + (total - 1) / capacity(layout) : 0;
}

int SectionPicker::first(const Layout& layout) const {
    return page(layout) * capacity(layout);
}

int SectionPicker::limit(const Layout& layout, int total) const {
    return visible() ? std::min(first(layout) + capacity(layout), total) : 0;
}

Box SectionPicker::item(const Layout& layout, int absoluteIndex) const {
    const int index = absoluteIndex - first(layout);
    const int count = capacity(layout);
    if (!visible() || index < 0 || index >= count) return {};
    const float width = (layout.width - 2 * margin + gap) / columns;
    const float height = (layout.rack - 12 - top + gap) / (count / columns);
    return xywh(margin + (index % columns) * width, top + (index / columns) * height,
                width - gap, height - gap);
}

int SectionPicker::hit(const Layout& layout, int total, float x, float y) const {
    const int end = limit(layout, total);
    for (int i = first(layout); i < end; ++i)
        if (inside(item(layout, i), x, y)) return i;
    return -1;
}

void SectionPicker::pageBy(const Layout& layout, int total, int direction) {
    if (!visible() || total <= 0) return;
    const int from = page(layout);
    const int to = std::clamp(from + direction, 0, pageCount(layout, total) - 1);
    selected = std::min(selected + (to - from) * capacity(layout), total - 1);
}

void SectionPicker::move(const Layout&, int total, int dx, int dy) {
    if (!visible() || total <= 0) return;
    // Left/right follow reading order. Up/down keep the column when possible.
    const int row = std::clamp(selected / columns + dy, 0, (total - 1) / columns);
    selected = std::clamp(row * columns + selected % columns + dx, 0, total - 1);
}
} // namespace piano::desktop
