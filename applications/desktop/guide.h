#pragma once

#include <span>

namespace piano {
struct Score;
struct HostStats;

namespace desktop {
struct Layout;
struct ViewState;

enum class Panel { Board, Force, History, Unison };
struct GuideCue {
    int frame; // Editorial timebase shared with the film. Playback uses seconds, never paint count.
    Panel view;
    int key; // 0 follows attacks.
    bool slow;
    const wchar_t* caption;

    constexpr double seconds() const noexcept { return frame / 30.; }
};

std::span<const GuideCue> guideFor(const Score& score);
bool isInsideGuide(std::span<const GuideCue> cues) noexcept;
bool followGuide(Layout& layout, ViewState& ui, double position);
bool collectBlow(ViewState& ui, const HostStats& stats, double position);

} // namespace desktop
} // namespace piano
