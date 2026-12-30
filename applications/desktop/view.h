#pragma once

#include "session/editor.h"
#include "session/performance.h"
#include "atelier/piano.h"
#include "guide.h"
#include "sections.h"
#include "unison.h"
#include <windows.h>
#include <d2d1.h>
#include <array>
#include <filesystem>
#include <iterator>
#include <string>
#include <map>
#include <memory>
#include <utility>
#include <vector>

namespace piano {
struct HostStats;

namespace desktop {
using Box = D2D1_RECT_F;
constexpr int bindings[] = {'A', 'W', 'S', 'E', 'D', 'F', 'T', 'G',         'Y',
                            'H', 'U', 'J', 'K', 'O', 'L', 'P', VK_OEM_PLUS, VK_OEM_1};
constexpr wchar_t cap[] = L"AWSEDFTGYHUJKOLP;:";
static_assert(std::size(bindings) + 1 == std::size(cap));

enum Control {
    None,
    Output,
    Input,
    Setup,
    Open,
    Rewind,
    Play,
    Timeline,
    Midi,
    Wav,
    Reset,
    Gain,
    Bright,
    Dynamics,
    Res,
    Room,
    Velocity,
    Down,
    Up,
    Soft,
    Sostenuto,
    Sustain,
    SoftDepth,
    SustainDepth,
    Silence,
    Keys,
    Inside,
    Courses,
    LowerKey,
    HigherKey,
    SlowAction,
    ForcePanel,
    KeepBlow,
    ResonanceView,
    HistoryPanel,
    HoldMotion,
    MotionPlot,
    UnisonPanel,
    FirstMode,
    SecondMode,
    ThirdMode,
    FourthMode,
    Follow,
    Guide,
    Sections,
    PriorSection,
    NextSection,
    SectionItem,
    PriorPage,
    NextPage,
    CloseSections,
    EditMode,
    SaveScore,
    Undo,
    Redo,
    Overview,
    Lane,
    NoteSlider,
    NoteValue,
    PreviousNote,
    NextNote,
    Preview,
    PlaySelection
};
constexpr int margin = 32;
constexpr float bar = 76;
constexpr float sidebar = 300;

std::wstring wide(const std::string& text);
std::wstring fixed(double value, int precision = 1);
bool accidental(int note);
bool inside(Box box, float x, float y);
Box xywh(float x, float y, float w, float h);
std::pair<int, int> rollRange(const ScoreEditor& editor);

struct Travel {
    float key{}, hammer{}, residual{}, induced{};
    float damper{}; // Prior key lift only. Pedal supports are sampled live.
};

struct CapturedBlow {
    HammerTrace trace;
    float speed{}, shift{};
};

struct Tour {
    std::span<const GuideCue> cues;
    bool enabled{};
    int index{-1};
    double start{};
    CapturedBlow first;

    const GuideCue* current() const { return index < 0 ? nullptr : &cues[index]; }
    const wchar_t* caption(double position) const;
    void restart(double position = 0) {
        start = position;
        index = -1;
        first.trace.midi = 0;
    }
    void stop() {
        enabled = false;
        restart();
    }
};

// A UI-side record of the snapshots actually seen. No audio samples,
// interpolation across releases or extra work on the rendering thread.
struct MotionSample {
    Mechanism mechanism;
    std::array<Travel, 88> launch;
};

class MotionHistory {
    static constexpr int capacity = 144;
    std::vector<MotionSample> samples;
    int first{}, cursor{-1}, through{-1}, rate{};
    std::uint64_t epoch{};

  public:
    void clear();
    void record(const Mechanism& now, const std::array<Travel, 88>& launch, int sampleRate);
    struct Stamp {
        std::uint64_t frame{}, epoch{};
    };
    Stamp end() const { return {last() < 0 ? 0 : at(last()).mechanism.frame, epoch}; }
    void pin(Stamp painted, float fraction);
    void step(int direction);
    bool pinned() const { return cursor >= 0; }
    int last() const { return pinned() ? through : int(samples.size()) - 1; }
    int selected() const { return pinned() ? cursor : last(); }
    const MotionSample& at(int i) const { return samples[(first + i) % capacity]; }
    double secondsBack(int index) const;
    bool gapBefore(int index) const;
    double impactBack(int index, int course) const;
    double seatedBack(int index, int course) const;
    // Use the pinned history's rate, even during a device change.
    double releaseBack(int index, int course) const;
    struct Press {
        float begin{}, end{}; // Fraction of interval ending at this snapshot.
        float priorEnd{-1};   // If present, the previous press lasted from 0 to priorEnd.
    };
    Press pressed(int index, int course) const;
};

// UI-thread state owned by Window. Draw only borrows it for a single paint.
struct ViewState {
    float mx = -1, my = -1;
    Control dragging{};
    int dragValue{};
    std::array<float, 128> glow{};
    int octave = 4, velocity = 80;
    bool slowRelease{}; // N modifies local key-up only.
    PedalInput pedals;
    Params settings{};
    std::wstring deviceName = L"システム既定の出力", midiName = L"未接続", notice;
    ULONGLONG noticeUntil{};
    std::filesystem::path source, destination;
    bool interior{}, editing{}, numberEntry{};
    int focusKey = 60;
    bool follow = true, slowAction = true, forcePanel{}, showResonance = true;
    bool historyPanel{};
    MotionHistory history;
    bool unisonPanel{};
    int partial{};
    UnisonTrail trail;
    bool boardVisible() const { return !historyPanel && !forcePanel && !unisonPanel; }
    CapturedBlow reference;
    Tour tour;
    SectionPicker picker;
    std::array<Travel, 88> launch{};
    int noteIndex{}, previewKey = -1;
    std::wstring digits;

    // One shot of lead-in: record the upcoming unison even when the
    // cutaway still shows the sympathetic response of a different key.
    int unisonKey() const {
        if (unisonPanel) return focusKey;
        if (!tour.enabled || !tour.current()) return 0;
        const auto next = size_t(tour.index + 1);
        return next < tour.cues.size() && tour.cues[next].view == Panel::Unison ? tour.cues[next].key : 0;
    }

    bool hasSelection(const ScoreEditor& editor) const {
        return editor.score() && noteIndex >= 0 && noteIndex < int(editor.notes().size());
    }
    bool canEdit(const ScoreEditor& editor) const { return editing && hasSelection(editor); }
};

// Reuse the exact geometry of the most recent paint for input dispatch.
// Sizes below are logical units. scale is pixels per logical unit.
struct Layout {
    struct Hammer {
        float x{}, y{}; // Top center in board coordinates.
        bool contact{};
    };
    struct Damper {
        float x{}, y{}, rest{}; // Head center at this paint and at rest.
        bool visible{};
    };
    float width = 1180, height = 710, scale = 1;
    float divider{}, rack{}, keyboard{}, bottom{};
    std::map<Control, Box> targets;
    std::array<Box, 128> keys{};
    std::array<Hammer, 88> hammers{};
    std::array<Damper, 88> dampers{};
    CapturedBlow painted; // What the user saw when they chose to keep a blow.
    MotionHistory::Stamp historyEnd{};
    int firstVisible{};

    bool resize(int pixelsWide, int pixelsHigh, bool interior = false);
    void setInterior(ViewState& ui, bool enable);
    void toggleForce(ViewState& ui);
    void toggleHistory(ViewState& ui);
    void toggleUnison(ViewState& ui);
    void releasePanel(ViewState& ui, bool keepTrail = false);
    bool scrub(ViewState& ui, float x) const;
    bool stacked() const { return rack - bar > 660.f; }
    Box grand() const;
    void mapCourses(const Mechanism& mechanism, const ViewState& ui);
    int courseAt(float x, float y) const;
    Box progress(bool sections = false) const;
    int capacity() const;
    void reveal(int noteIndex, int count);
    int columnAt(Box lane, float x) const;
    int hitKey(float x, float y) const;
    void setEditing(ViewState& ui, const ScoreEditor& editor, bool enable);
    void resetSelection(ViewState& ui);
    Control hit(float x, float y, const ViewState& ui, const ScoreEditor& editor) const;
    int hitOverview(const ScoreEditor& editor, Box area, float x, float y) const;
};

// The window samples transport exactly once per paint. No host, job or
// mutable document is exposed to the renderer.
struct Frame {
    const ScoreEditor& editor;
    const HostStats& stats;
    bool running, playing, saving;
    double position;
    std::string error;
    bool preparing{}, paused{};
};

class PianoView {
  public:
    PianoView();
    ~PianoView();
    void draw(HWND wnd, Layout& layout, const ViewState& ui, const Frame& frame);
    static void drawStill(IWICBitmap& bitmap, const ViewState& ui, const Frame& frame);

  private:
    struct Canvas;
    struct Scene;
    std::unique_ptr<Canvas> canvas;
};

} // namespace desktop
} // namespace piano
