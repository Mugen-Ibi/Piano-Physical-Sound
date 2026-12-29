#pragma once

#include <windows.h>
#include <d2d1.h>
#include <string>

namespace piano::desktop {
struct Layout;

std::wstring displayLabel(const std::string& label);

// Only the absolute selection persists. Recompute its page from the
// current layout so the selected section stays visible after a resize.
class SectionPicker {
  public:
    void open(int current, int total);
    void close() { selected = -1; }
    bool visible() const { return selected >= 0; }
    int cursor() const { return selected; }

    int page(const Layout& layout) const; // zero-based
    int pageCount(const Layout& layout, int total) const;
    int first(const Layout& layout) const;
    int limit(const Layout& layout, int total) const; // exclusive
    D2D1_RECT_F item(const Layout& layout, int absoluteIndex) const;
    int hit(const Layout& layout, int total, float x, float y) const;
    void pageBy(const Layout& layout, int total, int direction);
    void move(const Layout& layout, int total, int dx, int dy);

  private:
    int selected = -1;
};
} // namespace piano::desktop
