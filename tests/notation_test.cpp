#include "score/notation.h"
#include <cmath>
#include <iostream>
#include <limits>
#include <stdexcept>

namespace {
using namespace piano;
using namespace piano::notation;

void expect(bool ok, const char* reason) {
    if (!ok) throw std::runtime_error(reason);
}

template <class F> void rejects(F action) {
    try {
        action();
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::runtime_error("expected rejection");
}

void timing() {
    const TempoMap implicit;
    expect(implicit.seconds(1) == .5 && implicit.beats(.5) == 1, "default quarter-note tempo");
    const TempoMap map({{4, 90}, {2, 100}, {2, 60}, {0, 120}}, 2.);
    const auto& points = map.changes();
    expect(points.size() == 3 && points[1].bpm == 120 && points[1].seconds == .5 &&
               points[2].seconds == 1.5, "sort, scale and replace simultaneous tempos");
    for (double beat : {0., .25, 1.9999, 2., 2.0001, 3., 4., 4.125, 17.1})
        expect(std::abs(map.beats(map.seconds(beat)) - beat) < 1.e-12, "time inverse");
    expect(map.seconds(7) == 2.5, "final tempo extends past last change");
    rejects([] { TempoMap({{1, 501}}, 2.); });
    rejects([] { TempoMap({{std::numeric_limits<double>::quiet_NaN(), 90}}); });
    rejects([] { TempoMap({}, 0.); });
}

void codecs() {
    const std::string source =
        "# timing test\r\ntempo 2 60\r\nsection 2 B\r\nsection 0 A\r\npedal 0 96\r\n"
        "n 0 C4 2 64 RH\r\nn 2 E4,G4 1 72 RH -125\r\nend 4";
    auto score = decode(source, Format::Piano);
    expect(encodeText(score) == source && score.duration == 3., "source bytes and written rest");
    expect(sectionTimes(score) == std::vector<double>{0., 1.}, "marker times");
    expect(score.events.size() == 8 && score.events[0].type == 2 &&
               score.events[2].seconds == .875 && score.events.back().b == 0, "delayed chord and pedal");
    const auto report = analyzeScore(score);
    expect(report.find(R"("tempoQpm":[60,120],"tempoChanges":1)") != std::string::npos &&
               report.find(R"("name":"B","seconds":1,"voices":[{"name":"RH","notes":2)") != std::string::npos,
           "analysis must assign anticipations to written section");
    setNoteVelocity(score, 3, 101);
    expect(encodeText(score).find("72,101 RH") != std::string::npos, "chord member edit");
    const auto bytes = encodeMidi(score);
    const auto copy = decode(bytes, Format::Midi);
    expect(!canSavePiano(copy) && copy.duration == score.duration &&
               sectionTimes(copy) == sectionTimes(score) && score.events.size() == copy.events.size(),
           "SMF metadata");
    for (std::size_t i = 0; i < score.events.size(); ++i) {
        const auto& a = score.events[i];
        const auto& b = copy.events[i];
        expect(a.type == b.type && a.a == b.a && a.b == b.b && a.seconds == b.seconds,
               "SMF order or timing changed on tick-aligned input");
    }
    rejects([&] { encodeText(copy); });
    rejects([&] { decode(bytes.substr(0, bytes.size() - 1), Format::Midi); });
    rejects([] { decode("n 0 C4 1 64\nsection 2 missing", Format::Piano); });
    rejects([] { decode(std::string(maxBytes + 1, ' '), Format::Piano); });
    rejects([] { analyzeScore(Score{}); });
}

void markers() {
    auto tabbed = decode("title A\tB\nsection 0 A\tB\rC\nn 0 C4 1 60", Format::Piano);
    auto flat = decode(encodeMidi(tabbed), Format::Midi);
    expect(flat.title == "A B" && sectionMarks(flat).size() == 1 &&
               sectionMarks(flat).front().label == "A B C" &&
               sectionMarks(tabbed).front().label == "A\tB\rC", "single-line MIDI markers");
    expect(sectionMarks(Score{}).empty() &&
               sectionMarks(decode("n 0 C4 1 64", Format::Piano)).empty(), "no implicit markers");
    auto score = decode("tempo 2 60\nsection 3 終結\nsection 1 A & B\nsection 2 転調\n"
                        "section 2 第2主題　嬰ト短調  m.21\nn 2 C4,E4 1 70 RH -125\nend 4",
                        Format::Piano);
    auto check = [](const Score& s) {
        const auto marks = sectionMarks(s);
        expect(marks.size() == 4 && marks[0].label == "A & B" && marks[1].label == "転調" &&
                   marks[2].label == "第2主題　嬰ト短調  m.21" && marks[3].label == "終結",
               "UTF-8 labels or stable order at simultaneous markers");
        const auto times = sectionTimes(s);
        expect(times == std::vector<double>{.5, 1., 1., 2.}, "tempo change and anticipatory attack");
        for (std::size_t i = 0; i < marks.size(); ++i)
            expect(marks[i].seconds == times[i], "marker time differs from sectionTimes");
    };
    check(score);
    setNoteVelocity(score, 1, 90);
    check(decode(encodeText(score), Format::Piano));
    check(decode(encodeMidi(score), Format::Midi));
}

void releaseLimits() {
    // At the last beat there is one note off and one implied CC64 release.
    std::string source = "n 0 C4 1 80\n";
    for (int i = 0; i < 510; ++i)
        source += "pedal 1 64\n";
    const auto boundary = decode(source, Format::Piano);
    expect(boundary.events.size() == 513 && decode(encodeMidi(boundary), Format::Midi).events.size() == 513,
           "the 512-event boundary should round-trip");
    rejects([&] { decode(source + "pedal 1 64\n", Format::Piano); });
    rejects([&] { decode(source + "soft 1 64\n", Format::Piano); });

    // Separate the control count from the sliding-window event count.
    source = "n 0 C4 1 80\n";
    for (std::size_t i = 0; i < maxControls - 1; ++i)
        source += "pedal " + std::to_string(2 + i / 400) + " 64\n";
    expect(decode(source, Format::Piano).events.size() == maxControls + 2, "last CC slot is usable");
    rejects([&] { decode(source + "pedal 300 64\n", Format::Piano); });
}
} // namespace

int main() {
    try {
        timing();
        codecs();
        markers();
        releaseLimits();
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
