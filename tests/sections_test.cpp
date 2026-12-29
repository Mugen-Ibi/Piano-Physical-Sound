#include "desktop/sections.h"
#include "desktop/view.h"
#include <iostream>
#include <stdexcept>
#include <utility>

namespace {
using namespace piano::desktop;

void expect(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

void navigation() {
    Layout layout;
    layout.resize(1180, 710);
    SectionPicker picker;
    picker.open(0, 0);
    expect(!picker.visible() && picker.cursor() == -1 && picker.pageCount(layout, 0) == 0 &&
               picker.limit(layout, 0) == 0, "empty picker");
    picker.open(-1, 27);
    expect(picker.visible() && picker.cursor() == 0 && picker.page(layout) == 0, "before first marker");
    picker.move(layout, 27, -1, 0);
    picker.move(layout, 27, 0, -1);
    expect(picker.cursor() == 0, "start boundary");
    picker.move(layout, 27, 1, 0);
    picker.move(layout, 27, 0, 1);
    expect(picker.cursor() == 4, "row-major arrows");
    picker.pageBy(layout, 27, -1);
    expect(picker.cursor() == 4, "previous at first page");
    const int count = picker.limit(layout, 27);
    picker.pageBy(layout, 27, 1);
    expect(picker.page(layout) == 1 && picker.cursor() == count + 4, "retain page slot");
    picker.pageBy(layout, 27, -1);
    expect(picker.cursor() == 4, "return to same item");
    picker.open(count - 1, 27);
    picker.move(layout, 27, 1, 0);
    expect(picker.cursor() == count && picker.first(layout) == count, "advance across a page");
    picker.move(layout, 27, 0, -1);
    expect(picker.cursor() == count - 3 && picker.page(layout) == 0, "up across a page");

    const int partial = count + 1;
    picker.open(count - 1, partial);
    picker.pageBy(layout, partial, 1);
    picker.pageBy(layout, partial, 1);
    expect(picker.cursor() == count && picker.limit(layout, partial) == partial, "partial final page");
    auto only = picker.item(layout, count);
    expect(picker.hit(layout, partial, only.right + 10, only.top + 3) == -1, "unused final cell");
    picker.open(count - 1, partial);
    picker.move(layout, partial, 0, 1);
    expect(picker.cursor() == count, "down to incomplete row");
    picker.open(99, 27);
    picker.move(layout, 27, 1, 0);
    picker.move(layout, 27, 0, 1);
    expect(picker.cursor() == 26, "last marker");
    picker.close();
    picker.move(layout, 27, 1, 0);
    picker.pageBy(layout, 27, 1);
    expect(!picker.visible() && picker.hit(layout, 27, only.left, only.top) == -1, "closed picker");
}

void geometry(Layout& layout, int total) {
    SectionPicker picker;
    picker.open(0, total);
    const int pages = picker.pageCount(layout, total);
    int next = 0;
    for (int page = 0; page < pages; ++page) {
        expect(picker.page(layout) == page && picker.first(layout) == next, "contiguous pages");
        const int end = picker.limit(layout, total);
        expect(next < end && end <= total, "nonempty page");
        for (; next < end; ++next) {
            const auto b = picker.item(layout, next);
            expect(b.left >= margin && b.top >= bar + 54 && b.right <= layout.width - margin + .001f &&
                       b.bottom <= layout.rack - 12 + .001f && b.right > b.left && b.bottom > b.top,
                   "cell bounds");
            expect(picker.hit(layout, total, (b.left + b.right) / 2, (b.top + b.bottom) / 2) == next,
                   "absolute hit index");
            expect(picker.hit(layout, total, b.right + 2, b.top + 1) == -1 &&
                       picker.hit(layout, total, b.left + 1, b.bottom + 2) == -1, "grid gaps");
        }
        picker.pageBy(layout, total, 1);
    }
    expect(next == total, "all markers accessible");
}

void resize() {
    Layout layout;
    layout.rack = bar + 54 + 42 + 12;
    SectionPicker picker;
    picker.open(0, 27);
    expect(picker.limit(layout, 27) == 3 && picker.pageCount(layout, 27) == 9, "single row of three");
    geometry(layout, 27);
    picker.open(26, 27);
    for (bool interior : {false, true}) {
        for (auto [w, h] : {std::pair{1180, 710}, {840, 530}, {1440, 1920}, {2560, 1080}}) {
            expect(layout.resize(w, h, interior), "resize");
            expect(picker.cursor() == 26 && picker.first(layout) <= 26 && picker.limit(layout, 27) == 27,
                   "selection follows resize");
            const auto cell = picker.item(layout, 26);
            expect(picker.hit(layout, 27, cell.left + 1, cell.top + 1) == 26, "selection remains visible");
            geometry(layout, 1);
            geometry(layout, 27);
            geometry(layout, 4096);
        }
    }
}
} // namespace

int main() {
    try {
        navigation();
        resize();
        expect(displayLabel("第2主題　嬰ト短調  A & B") == L"第2主題　嬰ト短調  A & B", "Unicode label");
        expect(displayLabel("A\tB\rC\nD\xc2\x85" "E\u2028F\u2029G") == L"A B C D E F G",
               "single line label");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
