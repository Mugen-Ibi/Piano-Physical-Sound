#pragma once

#include "view.h"
#include "windows/host.h"
#include <stdexcept>
#include <wrl/client.h>

namespace piano::desktop {

// The acoustic model starts at launch. Travel is a visual reconstruction,
// timed from that strike, never a delay applied to the event or sound.
enum class Phase { Rest, Rising, Impact, Rebound, Checked, Return };
struct ActionPose {
    Phase phase;
    float key, hammer;
};
ActionPose pose(const CourseMotion& course, Travel start = {}, bool slow = true);
std::wstring keyStateText(const CourseMotion& course);

// Side section only. Rotations are local to each part's parent in degrees.
struct ActionLinks {
    float key, wippen, jack, lever, hammer;
    float lift, padBottom, rodJoint, feltBottom, railTop;
};
ActionLinks actionLinks(ActionPose action, const CourseMotion& course, Travel start, float rail);

struct Shift {
    float position, firstLoad;
};
Shift hammerShift(const CourseMotion& course, Phase phase, float current);

// The same gold pointer identifies the inspected note on both scales.
void focusMark(ID2D1RenderTarget& target, ID2D1SolidColorBrush& brush, float x, float y, float size);

// Only an actual sostenuto latch holds a course. Pedal depth alone does
// not tell us which dampers were raised when the pedal was pressed.
unsigned capturedDampers(const Mechanism& mechanism) noexcept;

// D2D may lose the device in either a cached layer or the main pass.
struct RecreateTarget : std::runtime_error {
    RecreateTarget() : std::runtime_error("Direct2D target lost") {}
};

bool observeMotion(ViewState& ui, const HostStats& stats, const HostStats& previous, bool playing);

// Both strokes use the same axes. Time starts at each first positive force.
struct ContactScale {
    float ms = 1, newtons{};
    explicit ContactScale(const HammerTrace* live, const HammerTrace* held);
    int sample(const HammerTrace& t, float position) const;
    static int peakSample(const HammerTrace& t);
};

struct Instrument {
    // The two wire planes and the casting above both have independent
    // silhouettes. Keep them and the moving parts on one render target.
    Microsoft::WRL::ComPtr<ID2D1Bitmap> plate, bass, frame, parts;
    void draw(ID2D1RenderTarget& target, const Layout& layout, const ViewState& ui,
              const Mechanism& mechanism, int rate, Box section, int hot);
    void pedal(ID2D1RenderTarget& target, float x, float y, float amount);
};

} // namespace piano::desktop
