// Exercise the real repertoire and its in-memory MIDI exports without a device.
#include "desktop/view.h"
#include "score/notation.h"
#include "windows/host.h"
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string_view>

namespace {
using namespace piano;
using namespace piano::desktop;
namespace fs = std::filesystem;

void expect(bool pass, const char* why) {
    if (!pass) throw std::runtime_error(why);
}

void checkEarlierFinale(const Score& score) {
    // Restore the six earlier releases in memory, keeping the test independent
    // of the research generator, the source edition and previous installations.
    auto text = *score.notation->source;
    constexpr std::string_view prefix = "foundation -6 ";
    constexpr std::string_view held = "0.98";
    size_t pos = 0;
    for (const auto* gate : {"0.592363", "0.61772", "0.592235", "0.61764", "0.592192", "0.6176"}) {
        pos = text.find(prefix, pos);
        expect(pos != std::string::npos, "missing tied G#3");
        pos += prefix.size();
        expect(text.compare(pos, held.size(), held) == 0, "early G#3 release");
        text.replace(pos, held.size(), gate);
    }
    auto earlier = notation::decode(text, notation::Format::Piano);
    auto midi = notation::decode(notation::encodeMidi(earlier), notation::Format::Midi);
    const auto* cues = guideFor(score).data();
    expect(guideFor(earlier).data() == cues && guideFor(midi).data() == cues, "earlier finale guide");
}

void exercise(const fs::path& root, const char* name, size_t count, int markers) {
    auto score = loadScore(root / "examples" / (std::string(name) + ".piano"));
    std::cout << name << std::endl;
    auto cues = guideFor(score);
    expect(cues.size() == count, "missing guide");
    auto midi = notation::decode(notation::encodeMidi(score), notation::Format::Midi);
    expect(guideFor(midi).data() == cues.data(), "MIDI identifies the same performance");
    expect(isInsideGuide(cues) == (std::string_view(name) == "inside"), "diagnostic for Inside");
    for (const Score* source : {&score, &midi}) {
        auto sections = sectionMarks(*source);
        expect(int(sections.size()) == markers, "missing markers");
        for (const auto& m : sections)
            expect(m.seconds >= 0 && m.seconds <= source->duration, "marker outside score");
    }
    auto edited = score;
    if (std::string_view(name) == "release") {
        for (auto& e : edited.events)
            if (e.type == 0) e.b = 0;
        expect(guideFor(edited).empty(), "missing release velocities should invalidate this guide");
        edited = score;
    }
    edited.title = "A copy";
    for (auto& e : edited.events)
        if (e.type == 1) e.b = 35;
    expect(guideFor(edited).data() == cues.data(), "velocity edits keep the guide");
    edited.events.front().a++;
    expect(guideFor(edited).empty(), "different pitch or pedal");
    edited = score;
    edited.events.back().seconds += .1;
    expect(guideFor(edited).empty(), "different timing");
    Layout layout;
    ViewState ui;
    ui.tour.cues = cues;
    layout.setInterior(ui, true);
    ui.tour.enabled = true;
    ui.reference.trace.midi = 22;
    ui.dragging = SustainDepth;
    layout.resize(1180, 710, true);
    layout.targets[SustainDepth] = xywh(0, 0, 100, 100);
    expect(cues.front().frame == 0 && cues.back().seconds() < score.duration + 4, "time range");
    for (const auto& c : cues) {
        layout.targets[Courses] = layout.grand();
        if (c.frame) expect(!followGuide(layout, ui, c.seconds() - .000001), "early cut");
        expect(followGuide(layout, ui, c.seconds()) && ui.tour.current() == &c && c.caption[0], "cue boundary");
        expect(ui.tour.caption(c.seconds()) == c.caption, "old commentary persisted across view change");
        expect(!layout.targets.count(Courses) && layout.targets.count(SustainDepth) &&
                   ui.dragging == SustainDepth, "cut during pedal drag");
        expect(ui.historyPanel == (c.view == Panel::History) && ui.forcePanel == (c.view == Panel::Force) &&
               ui.unisonPanel == (c.view == Panel::Unison) && (!ui.unisonPanel || ui.partial == 0) &&
               ui.slowAction == c.slow && ui.follow == !c.key && (!c.key || ui.focusKey == c.key),
               "incorrect view");
        expect(!ui.tour.first.trace.midi && ui.reference.trace.midi == 22, "separate references");
        if (markers == 6 && c.frame == 120) {
            expect(ui.focusKey == 48 && ui.unisonKey() == 60, "prepare C4 while showing C3");
            Mechanism m;
            Unison u;
            u.midi = 60;
            u.wires = 3;
            u.modes = 4;
            u.v[0][0] = .25f;
            expect(ui.trail.record(60, m, 48000, &u), "observe lead-in");
            ui.partial = 3;
        } else if (c.view == Panel::Unison) {
            expect(ui.focusKey == 60 && ui.unisonKey() == 60 && ui.trail.size() == 1 &&
                   ui.trail.at(0).total[0] == .25f, "lost lead-in during guided cut");
        } else {
            expect(!ui.unisonKey() && !ui.trail.size(), "left hidden unison inspection active");
        }
        if (ui.forcePanel) {
            HostStats stats;
            auto& contact = stats.contacts.focus;
            contact.midi = c.key;
            contact.count = 19;
            auto& key = stats.mechanism.courses[c.key - 21];
            key.speed = 1.7f;
            key.elapsed = .05f;
            expect(!collectBlow(ui, stats, c.seconds() + .06), "incomplete observation");
            contact.complete = true;
            expect(!collectBlow(ui, stats, c.seconds()), "strike from an earlier passage");
            stats.pendingTransport = true;
            expect(!collectBlow(ui, stats, c.seconds() + 1), "pending seek reused old observation");
            stats.pendingTransport = false;
            ui.tour.start = c.seconds() + .04;
            expect(!collectBlow(ui, stats, c.seconds() + .06), "strike before seek");
            ui.tour.start = 0;
            expect(collectBlow(ui, stats, c.seconds() + .06), "first complete blow");
            ++contact.strike;
            ++key.strike;
            expect(!collectBlow(ui, stats, c.seconds() + .1) && ui.tour.first.trace.strike == 0,
                   "first blow overwritten");
        }
    }
    if (markers == 27) {
        checkEarlierFinale(score);
        for (const auto* source : {&score, &midi}) {
            const auto bars = sectionMarks(*source);
            // Visit the recapitulation out of order. A change of text
            // must not change the camera or erase the user's reference.
            followGuide(layout, ui, 260);
            const auto* shot = ui.tour.current();
            for (const auto& [index, word] : {
                     std::pair{20, L"コーダ"}, {16, L"第 2 主題"}, {19, L"結尾主題"},
                     {17, L"ニ長調"}, {18, L"和音の反復"}, {16, L"第 2 主題"}}) {
                auto pos = bars[index].seconds;
                expect(!followGuide(layout, ui, pos) && ui.tour.current() == shot &&
                           ui.reference.trace.midi == 22, "words moved camera or cleared reference");
                expect(std::wstring_view(ui.tour.caption(pos)).find(word) != std::wstring_view::npos,
                       "wrong listening point at section");
            }
        }
        int captions = 0;
        const wchar_t* previous = nullptr;
        for (int frame = 0; frame < 12437; ++frame) {
            const double pos = frame / 30.;
            followGuide(layout, ui, pos);
            if (const auto* text = ui.tour.caption(pos); text != previous) {
                expect(text && text[0], "blank guide");
                previous = text;
                ++captions;
            }
        }
        expect(captions == 49, "skipped listening point");
    }
    expect(followGuide(layout, ui, 0) && ui.tour.index == 0, "seek to start");
    ui.tour.stop();
    expect(!followGuide(layout, ui, 7.) && !ui.tour.current() && !ui.tour.caption(290.), "manual control");
    ui.picker.open(5, markers);
    layout.resetSelection(ui);
    expect(!ui.picker.visible() && ui.tour.cues.empty(), "new document");
    if (markers == 27) {
        std::ifstream script(root / "tests" / "moonlight_views.txt");
        std::string line;
        size_t i = 0;
        while (std::getline(script, line)) {
            if (line.empty() || line.front() == '#') continue;
            std::istringstream row(line);
            int frame{}, pitch{}, slow{};
            std::string panel;
            expect(i < cues.size() && (row >> frame >> panel >> pitch >> slow), "film cue");
            const auto& cue = cues[i++];
            auto mode = cue.view == Panel::Board ? "board" : cue.view == Panel::Force ? "force" : "history";
            expect(cue.frame == frame && panel == mode && cue.key == pitch && cue.slow == bool(slow),
                   "guide differs from the concert film");
        }
        expect(i == count, "missing film cues");
    }
}
} // namespace

int main(int argc, char** argv) try {
    expect(argc == 2, "expected root");
    exercise(argv[1], "inside", 10, 6);
    exercise(argv[1], "touch", 3, 3);
    exercise(argv[1], "release", 6, 5);
    exercise(argv[1], "moonlight-iii", 28, 27);
    expect(guideFor(loadScore(fs::path(argv[1]) / "examples" / "spindle.piano")).empty(), "unrelated score");
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
