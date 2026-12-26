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
    expect(layout.hit(progress.left, progress.top, true) == Timeline &&
               layout.hit(progress.left, progress.top, false) == None,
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
    layout.targets[Lane] = b;
    expect(layout.hit(32, 100, true) == Lane && layout.hit(832, 100, true) == None, "half-open bounds");
    expect(!layout.resize(0, 0) && layout.targets.count(Lane), "minimized view");
    expect(layout.resize(1680, 1050) && !layout.targets.count(Lane), "stale hit target after resize");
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
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
