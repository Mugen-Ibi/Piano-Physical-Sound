// Exercise the real repertoire and its in-memory MIDI exports without a device.
#include "desktop/view.h"
#include "score/notation.h"
#include "windows/host.h"
#include <fstream>
#include <iostream>
#include <sstream>
#include <stdexcept>

namespace {
using namespace piano;
using namespace piano::desktop;
namespace fs = std::filesystem;

void expect(bool pass, const char* why) {
    if (!pass) throw std::runtime_error(why);
}
void exercise(const fs::path& root, const char* name, size_t count, int markers) {
    auto score = loadScore(root / "examples" / (std::string(name) + ".piano"));
    std::cout << name << std::endl;
    auto cues = guideFor(score);
    expect(cues.size() == count, "missing guide");
    auto midi = notation::decode(notation::encodeMidi(score), notation::Format::Midi);
    expect(guideFor(midi).data() == cues.data(), "MIDI identifies the same performance");
    for (const Score* source : {&score, &midi}) {
        auto sections = sectionMarks(*source);
        expect(int(sections.size()) == markers, "missing markers");
        for (const auto& m : sections)
            expect(m.seconds >= 0 && m.seconds <= source->duration, "marker outside score");
    }
    auto edited = score;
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
        expect(!layout.targets.count(Courses) && layout.targets.count(SustainDepth) &&
                   ui.dragging == SustainDepth, "cut during pedal drag");
        expect(ui.historyPanel == (c.view == Panel::History) && ui.forcePanel == (c.view == Panel::Force) &&
               ui.slowAction == c.slow && ui.follow == !c.key && (!c.key || ui.focusKey == c.key),
               "incorrect view");
        expect(!ui.tour.first.trace.midi && ui.reference.trace.midi == 22, "separate references");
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
    expect(followGuide(layout, ui, 0) && ui.tour.index == 0, "seek to start");
    ui.tour.stop();
    expect(!followGuide(layout, ui, 7.) && !ui.tour.current(), "manual control");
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
    exercise(argv[1], "inside", 9, 6);
    exercise(argv[1], "touch", 3, 3);
    exercise(argv[1], "moonlight-iii", 28, 27);
    expect(guideFor(loadScore(fs::path(argv[1]) / "examples" / "spindle.piano")).empty(), "unrelated score");
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
