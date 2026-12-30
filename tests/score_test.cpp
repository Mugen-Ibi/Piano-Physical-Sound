#include "score/score.h"
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>

namespace fs = std::filesystem;
using namespace piano;

namespace {
void expect(bool ok, const char* reason) {
    if (!ok)
        throw std::runtime_error(reason);
}
template <class F> void rejects(F action, const char* reason) {
    try {
        action();
    } catch (const std::runtime_error&) {
        return;
    }
    throw std::runtime_error(reason);
}
bool near(double a, double b) {
    return std::abs(a - b) < 1e-7;
}

std::string encoded(std::initializer_list<unsigned int> bytes) {
    std::string binary;
    for (auto c : bytes)
        binary += char(c);
    return binary;
}
std::string chunk(const std::string& bytes) {
    expect(bytes.size() < 256, "test chunk too large");
    return "MTrk" + encoded({0, 0, 0, unsigned(bytes.size())}) + bytes;
}
struct Fixture {
    fs::path dir =
        "score-test-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
    fs::path source = dir / "input.piano", midi = dir / "import.mid", saved = dir / u8"楽曲.midi",
             edited = dir / u8"改訂.piano", copy = dir / "copy.piano";
    Fixture() { expect(fs::create_directory(dir), "could not create test directory"); }
    ~Fixture() {
        std::error_code ec;
        for (auto& f : {source, midi, saved, edited, copy, dir})
            fs::remove(f, ec);
    }
    Score load(const std::string& data, bool binary = false) {
        auto path = binary ? midi : source;
        std::ofstream file(path, std::ios::binary);
        file << data;
        file.close();
        expect(bool(file), "could not write fixture");
        return loadScore(path);
    }
};

std::string readBytes(const fs::path& path) {
    std::ifstream data(path, std::ios::binary);
    expect(bool(data), "could not open saved score");
    return {std::istreambuf_iterator<char>(data), std::istreambuf_iterator<char>()};
}

void velocityEditing() {
    Fixture f;
    const std::string header = "\xef\xbb\xbf# 演奏用\r\nvoice RH .5\r\nhairpin 0 2 RH 0 8\r\n"
                               "vary 0 * RH 1 -3 0.8 5\r\npedal 0 72\r\n";
    const std::string input = header +
        "\tn 1 G4,C4,E4 1  43,58,86 RH -20 .9 lift=023\r\nn 0 G3,C3,E3 1 +55 LH\r\nn 3 C5 1 90";
    auto score = f.load(input);
    auto copy = score;
    expect(canSavePiano(score) && !canSavePiano(Score{}), "source availability");
    expect(score.events[0].type == 2 && score.events[1].b == 55 && score.events[4].a == 68 &&
               score.events[4].b == 23 && score.events[5].b == 30 && score.events[6].b == 44,
           "chord member order, gain or hairpin");
    for (size_t i = 10; i <= 12; ++i) {
        const auto& off = score.events.at(i);
        expect(off.type == 0 && off.a == score.events[i - 6].a && off.b == 23 && near(off.seconds, .845),
               "release velocity or timing changed by chord edits");
    }
    auto before = analyzeScore(score);
    rejects([&] { setNoteVelocity(score, 0, 54); }, "edited a pedal");
    rejects([&] { setNoteVelocity(score, 7, 54); }, "edited a release");
    rejects([&] { setNoteVelocity(score, score.events.size(), 54); }, "edited beyond score");
    for (int value : {-1, 0, 128, 999})
        rejects([&] { setNoteVelocity(score, 2, value); }, "invalid velocity accepted");
    expect(score.notation == copy.notation && score.events[2].b == 55 && analyzeScore(score) == before,
           "invalid edit changed source");
    setNoteVelocity(score, 5, 127);
    auto standalone = score.notation.get();
    setNoteVelocity(score, 2, 1);
    setNoteVelocity(score, 13, 104);
    expect(score.notation.get() == standalone && score.notation != copy.notation,
           "notation must detach on the first shared edit only");
    expect(analyzeScore(copy) == before && copy.events[5].b == 30 && score.events[5].b == 127 &&
               analyzeScore(score).find("\"velocityRange\":[23,127]") != std::string::npos,
           "score or notation edits leaked to a snapshot");
    rejects([&] { savePiano(score, f.source); }, "source overwrite");
    rejects([&] { savePiano(score, f.midi); }, "incorrect output suffix");
    expect(readBytes(f.source) == input, "source changed");
    savePiano(score, f.edited);
    const std::string expected = header +
        "\tn 1 G4,C4,E4 1  43,=127,86 RH -20 .9 lift=023\r\nn 0 G3,C3,E3 1 +55,1,+55 LH\r\nn 3 C5 1 104";
    expect(readBytes(f.edited) == expected, "source formatting or chord order lost");
    auto round = loadScore(f.edited);
    expect(analyzeScore(round) == analyzeScore(score), "edited score analysis did not round trip");
    for (size_t i = 0; i < score.events.size(); ++i) {
        const auto& a = score.events[i];
        const auto& b = round.events.at(i);
        expect(a.type == b.type && a.a == b.a && a.b == b.b && a.seconds == b.seconds,
               "edited .piano changed a performed event");
    }
    setNoteVelocity(score, 5, 30);
    setNoteVelocity(score, 2, 55);
    setNoteVelocity(score, 13, 90);
    savePiano(score, f.copy);
    expect(readBytes(f.copy) == input, "reverting edits changed original bytes");
    saveMidi(round, f.midi);
    auto midi = loadScore(f.midi);
    expect(!canSavePiano(midi) && midi.events[5].b == 127, "MIDI source handling");
    rejects([&] { savePiano(midi, f.dir / "invalid.piano"); }, "fabricated source from MIDI");
    setNoteVelocity(midi, 5, 2);
    saveMidi(midi, f.saved);
    auto exported = loadScore(f.saved);
    expect(exported.events[5].b == 2 && exported.events[11].b == 23, "MIDI strike or release edit lost");

    for (std::string field : {"12,13", "1,2,3,4", "0,2,3", "1,2,128", "1,=0,3", "=128", "=", "1,==2,3",
                              "1,,3", ",2,3", "1,2,", "1, 2,3", "1,2.4,3"})
        rejects([&] { f.load("n 0 C4,E4,G4 1 " + field + "\n"); }, "invalid velocity list accepted");
    rejects([&] { f.load("n 0 C4 1 32,44\n"); }, "extra velocity on single note");
    rejects([&] { f.load("n 0 C4,E4 1 65,110\nvary 0 1 * 0 20\n"); }, "bad effective velocity accepted");
    auto padded = f.load("n 0 C4,E4 1 " + std::string(4081, ' ') + "64");
    setNoteVelocity(padded, 0, 127);
    auto tooWide = f.dir / "too-wide.piano";
    rejects([&] { savePiano(padded, tooWide); }, "expanded chord exceeded parser line limit");
    expect(!fs::exists(tooWide), "validation failed after opening output");
}

void releaseVelocities() {
    Fixture f;
    const std::string note = "piano 1\nn 0 C4 1 72";
    const auto plain = f.load(note);
    expect(plain.events.at(1).b == 0, "default release velocity");
    for (int value : {0, 1, 63, 64, 127}) {
        const auto s = f.load(note + " main 0 1 lift=" + std::to_string(value));
        expect(s.events.at(1).type == 0 && s.events[1].b == value && analyzeScore(s) == analyzeScore(plain),
               "release lost or affected strike analysis");
    }
    // Piano 1 voice names were arbitrary. Never reinterpret an existing
    // voice field as an off velocity: the new suffix follows the gate.
    const auto legacy = f.load(note + " lift=23");
    expect(legacy.events.at(1).b == 0, "voice name was read as a lift");
    for (std::string tail : {"RH lift=23", "RH 0 lift=23", "RH 0 1 23", "RH 0 1 lift=",
                             "RH 0 1 lift=-1", "RH 0 1 lift=128", "RH 0 1 lift=1.5", "RH 0 1 lift=1,2",
                             "RH 0 1 lift=+2", "RH 0 1 lift=4x", "RH 0 1 lift=2 lift=3", "RH 0 1 lift=2 x"})
        rejects([&] { f.load(note + " " + tail); }, "invalid or misplaced lift accepted");

    const auto header = "MThd" + encoded({0, 0, 0, 6, 0, 0, 0, 1, 0, 96});
    auto parse = [&](const std::string& bytes) {
        return f.load(header + chunk(bytes + encoded({0, 0xff, 0x2f, 0})), true);
    };
    auto score = parse(encoded({
        0, 0x90, 60, 90, 24, 60, 91, 24, 0x91, 60, 92, // same channel, then another owner
        12, 0x81, 60, 12, 12, 60, 13,                  // second off has no owner on channel 2
        12, 0x80, 60, 14, 12, 60, 63,                  // only the last release counts
        0, 0x90, 60, 87, 24, 60, 0,                   // note-on zero at running status
        0, 0x90, 62, 80, 0, 64, 81, 24, 0x80, 62, 0, 0, 64, 127,
    }));
    expect(score.events.size() == 12 && score.events[1].b == 0 && score.events[3].b == 0 &&
               score.events[5].b == 63 && near(score.events[5].seconds, .5) &&
               score.events[7].b == 0 && score.events[10].b == 0 && score.events[11].b == 127,
           "SMF running status, retrigger or final release ownership");
    saveMidi(score, f.saved);
    const auto round = loadScore(f.saved);
    expect(round.events.size() == score.events.size(), "retrigger count changed on export");
    for (size_t i = 0; i < score.events.size(); ++i) {
        const auto& a = score.events[i];
        const auto& b = round.events[i];
        expect(a.type == b.type && a.a == b.a && a.b == b.b && near(a.seconds, b.seconds),
               "SMF release changed on export");
    }
    rejects([&] { parse(encoded({0, 0x90, 60, 80, 96, 0x80, 60, 128})); }, "bad SMF release byte");
    const auto bad = f.dir / "bad.mid";
    for (int value : {-1, 128}) {
        score.events[5].b = value;
        rejects([&] { saveMidi(score, bad); }, "bad release exported");
        expect(!fs::exists(bad), "invalid release left a file");
    }
}
} // namespace

int main() {
    try {
        velocityEditing();
        releaseVelocities();
        Fixture f;
        auto s = f.load("\xef\xbb\xbf"
                        R"(piano 1
# Written rhythm and performed timing are independent.
title 淡い "光"
meter 3/4
key D minor
section 1:1 A
tempo 1:1 60
tempo 1:2 120
voice LH 0.75
n 1:1 D3,F3,A3 2 80 LH
n 1:2 C#4 1 80 RH 20 0.5
pedal 0 96
soft 1:1 50
sostenuto 1:2 127
n 1:3 Bb4 0.8 75 RH
n 2:1 A0,C8 1 22
end 3:1
)");
        expect(s.title == "淡い \"光\"" && near(s.duration, 3.5), "metadata and final rest");
        expect(s.events.size() == 20, "seven notes and three paired controllers");
        expect(s.events[0].type == 2 && s.events[1].a == 67 && s.events[2].a == 50 && s.events[2].b == 60,
               "CC ordering or voice gain");
        expect(s.events[6].a == 61 && near(s.events[6].seconds, 1.02) && near(s.events[7].seconds, 1.27),
               "gate and offset");
        expect(near(s.events[8].seconds, 1.5), "tempo change inside note");
        expect(s.events.back().type == 2 && !s.events.back().b && near(s.events.back().seconds, s.duration),
               "pedal release");
        auto j = analyzeScore(s);
        expect(j.find("\"key\":\"D minor\"") != std::string::npos &&
                   j.find("\"peakKeys\":4") != std::string::npos &&
                   j.find("淡い \\\"光\\\"") != std::string::npos,
               "analysis or JSON escaping");
        saveMidi(s, f.saved);
        rejects([&] { saveMidi(s, f.saved); }, "overwrote file");
        rejects([&] { saveMidi(s, f.source); }, "wrote MIDI to source extension");
        auto rt = loadScore(f.saved);
        expect(rt.title == s.title && rt.events.size() == s.events.size() && near(rt.duration, s.duration),
               "SMF roundtrip metadata");
        expect(analyzeScore(rt).find("\"meter\":\"3/4\"") != std::string::npos &&
                   analyzeScore(rt).find("\"key\":\"D minor\"") != std::string::npos,
               "SMF key and meter");
        for (size_t i = 0; i < rt.events.size(); ++i) {
            auto a = s.events[i], b = rt.events[i];
            expect(a.a == b.a && a.b == b.b && a.type == b.type && std::abs(a.seconds - b.seconds) < .0001,
                   "SMF event roundtrip");
        }

        auto revision = f.load(R"(speed 2
tempo 0 60
n 0 60 1 80 RH
n 1 61 1 81 LH
n 2 63 1 82 RH
vary 0 * * 0 -5
vary 1 2 LH 12 -10 .5 +10
)");
        expect(near(revision.duration, 1.5) && revision.events[0].b == 75 && revision.events[4].b == 77,
               "global edit or tempo scaling");
        expect(revision.events[2].b == 66 && revision.events[2].a == 73 &&
                   near(revision.events[3].seconds, .76),
               "partial edit interval and timing");
        expect(sectionTimes(revision).empty() && sectionTimes(Score{}).empty(),
               "no implicit section or end marker");
        expect(sectionTimes(rt) == std::vector<double>{0}, "SMF marker roundtrip");

        auto reprise = f.load(R"(meter 5/4
tempo 0 60
tempo 9:1 120
section 13:1 Return
section 9:1 B
section 1:1 A
n 1:1.5 G4 .5 50 RH
n 1:2 Bb4 .5 60 RH
n 1:2.5 D5,F5 1.5 70 RH
n 1:4 Eb5 2 50 RH
n 8:5.99 F3 .1 28 LH 50
n 9:1 G4 1 55 RH -20
n 9:2 Bb4 1 65 RH
n 9:3 F5 1 75 RH
n 9:4 Eb5 2 65 RH
n 13:1.5 A4 .5 55 RH
n 13:2 C5 .5 65 RH
n 13:2.5 G5 1.5 75 RH
n 13:4 F5 2 65 RH
n 16:1 G4 1 55 RH
n 16:2 Bb4 1 65 RH
n 16:3 F5 1 75 RH
n 16:4 Eb5 2 65 RH
)");
        expect(sectionTimes(reprise) == std::vector<double>({0, 40, 50}),
               "sorted section starts with tempo map");
        auto result = analyzeScore(reprise);
        expect(
            result.find(
                R"("name":"A","seconds":0,"voices":[{"name":"LH","notes":1,"meanVelocity":28},{"name":"RH","notes":5,"meanVelocity":60}])") !=
                    std::string::npos &&
                result.find(
                    R"("name":"B","seconds":40,"voices":[{"name":"RH","notes":4,"meanVelocity":65}])") !=
                    std::string::npos,
            "section statistics follow written positions rather than offset attacks");
        auto echoes = [&](int bar) {
            const auto start = result.find("{\"bar\":" + std::to_string(bar) + ",\"notes\":");
            const auto field = result.find("\"voiceEchoes\":[", start);
            return result.substr(field, result.find(']', field) - field + 1);
        };
        expect(
            echoes(1) == R"("voiceEchoes":[])" &&
                echoes(9) == R"("voiceEchoes":[{"name":"RH","bar":1,"match":"rhythmChanged"}])" &&
                echoes(13) ==
                    R"("voiceEchoes":[{"name":"RH","bar":1,"match":"exact"},{"name":"RH","bar":9,"match":"rhythmChanged"}])" &&
                echoes(16) ==
                    R"("voiceEchoes":[{"name":"RH","bar":1,"match":"rhythmChanged"},{"name":"RH","bar":9,"match":"exact"}])",
            "voice intervals, chord tops and alternate rhythmic settings");

        auto analysis = analyzeScore(f.load(R"(meter 3/4
key C major
n 0 C4 1 80
n 1 E4 1 80
n 2 G4 1 80
n 3 D4 1 80
n 4 F#4 1 80
n 5 A4 1 80
n 6 C3,F4 1 60 LH
)"));
        expect(analysis.find("\"echoOf\":1") != std::string::npos &&
                   analysis.find("\"chord\":\"C\"") != std::string::npos &&
                   analysis.find("\"chord\":\"D\"") != std::string::npos &&
                   analysis.find("span exceeds octave") != std::string::npos,
               "motif, harmony and playability");

        const auto incomplete = analyzeScore(f.load("n 0 C3,E3,F#3 1 65\n"));
        expect(incomplete.find("\"chord\":null") != std::string::npos, "do not infer absent sevenths");
        const auto ambiguous = analyzeScore(f.load(R"(n 0 G2,Bb3,D4,F4 4 60
n 4 Bb2,D3,F3,G4 4 60
n 8 E2,G3,C4 4 60
)"));
        expect(ambiguous.find("\"chord\":\"Gm7\"") != std::string::npos &&
                   ambiguous.find("\"chord\":\"Bb6\"") != std::string::npos &&
                   ambiguous.find("\"bass\":\"E\",\"chord\":\"C\"") != std::string::npos,
               "bass as tie-break for ambiguous chords and tolerance of inversions");

        auto poly = analyzeScore(f.load(R"(key D# minor
n 0 C4 1 70 LH
n 0 G4 1 70 RH
n 1 D4 1 70 LH
n 1 A4 1 70 RH
n 2 B3 1 70 LH
n 2 C5 1 70 RH
n 3 B3 1 70 LH
n 3 D5 1 70 RH 12 1.2
)"));
        expect(poly.find("\"similar\":1,\"contrary\":1,\"oblique\":1,\"parallelPerfect\":1") !=
                       std::string::npos &&
                   poly.find("\"key\":\"D# minor\"") != std::string::npos &&
                   poly.find("\"bar\":2") == std::string::npos,
               "outer motion, written tonic and bar count independent of rubato");

        auto smfHeader = "MThd" + encoded({0, 0, 0, 6, 0, 1, 0, 2, 1, 0xe0});
        auto end = encoded({0, 0xff, 0x2f, 0});
        auto tempo =
            encoded({0, 0xff, 0x51, 3, 0x07, 0xa1, 0x20, 0x83, 0x60, 0xff, 0x51, 3, 0x0f, 0x42, 0x40});
        auto stream = encoded({0,    0xc0, 0, 0,    0x91, 60,  90, 0x83, 0x60, 60, 0,    0,    0xf0, 2,
                               0x42, 0xf7, 0, 0xb1, 64,   100, 0,  0x91, 62,   64, 0x83, 0x60, 62,   0});
        auto good = smfHeader + chunk(tempo + end) + chunk(stream + end);
        auto imported = f.load(good, true);
        expect(near(imported.duration, 1.5) && imported.events.size() == 6 &&
                   near(imported.events[1].seconds, .5) && imported.events[2].a == 64 &&
                   imported.events[3].a == 62,
               "SMF1 tempo, running status, SysEx, note-on zero, CC");
        for (size_t n = 0; n < good.size(); ++n)
            rejects([&] { f.load(good.substr(0, n), true); }, "truncated MIDI accepted");
        for (auto bad :
             {encoded({0, 60, 80}), encoded({0, 0x90, 60, 90}), encoded({0, 0x90, 60, 128}),
              encoded({0xff, 0xff, 0xff, 0xff, 0x7f, 0x90, 60, 90}), encoded({0, 0xff, 0x51, 3, 0, 0, 0}),
              encoded({0, 0xf0, 0x7f}), encoded({0, 0xff, 0x58, 4, 4, 255, 0, 0})})
            rejects([&] { f.load(smfHeader + chunk(tempo + end) + chunk(bad + stream + end), true); },
                    "malformed MIDI accepted");

        auto shaped = f.load(R"(tempo 0 60
tempo 1 120
n 0 C4 0.5 70 RH
n 1 D4 0.5 70 RH
n 1 C3 0.5 48 LH
n 2 E4 0.5 70 RH
hairpin 0 2 RH -10 6
sweep pedal 0 1 0 84
sweep pedal 1 2 84 0
soft 0 80
sweep soft 0 2 80 0
)");
        int count = 0, prev = -1, soft = 128, peak = 0;
        for (auto& e : shaped.events) {
            if (e.type == 1) {
                int wanted = e.a == 48 ? 48 : e.a == 60 ? 60 : e.a == 62 ? 68 : 70;
                expect(e.b == wanted, "hairpin voice, midpoint or boundary");
            } else if (e.type == 2 && e.a == 64) {
                expect(e.seconds <= 1 ? e.b > prev : e.b < prev, "nonmonotonic sweep");
                if (e.b == 84) {
                    ++peak;
                    expect(near(e.seconds, 1.), "misplaced pedal peak");
                }
                if (e.seconds > 1 && e.b == 0)
                    expect(near(e.seconds, 1.5), "sweep ignored tempo");
                prev = e.b;
                ++count;
            } else if (e.type == 2 && e.a == 67) {
                expect(e.b < soft, "duplicate shared endpoint");
                soft = e.b;
            }
        }
        expect(count > 80 && peak == 1 && prev == 0 && soft == 0, "missing controller curve");
        expect(analyzeScore(shaped).find("\"velocityRange\":[60,70]") != std::string::npos, "velocity range");
        std::string valid = "n 0 C4 1 55\n";
        for (std::string bad : {"hairpin 0 0 * -1 4\n", "hairpin 0 1 * 99 0\n", "hairpin 0 1 nobody 1 2\n",
                                "sweep pedal 0 1 0 128\n", "sweep soft 1 0 0 90\n", "sweep soft 0 2 3 3\n",
                                "sweep sostenuto 0 1 0 127\n", "sweep pedal 0 1 5 99\npedal .5 0\n",
                                "sweep pedal 0 1 0 80\nsweep pedal 1 2 60 0\n",
                                "sweep pedal 0 1 0 80\nsweep pedal .8 1.2 80 0\n"})
            rejects([&] { f.load(bad + valid); }, "invalid controller or hairpin accepted");
        for (const auto* bad : {"title \xc0\x80\n",
                                "title \xed\xa0\x80\n",
                                "title \xf4\x90\x80\x80\n",
                                "meter 4/3\n",
                                "meter 3/4\nn 1:4 A3 1 80\n",
                                "n 1 A8 1 64\n",
                                "n 1 C4 0 85\n",
                                "n 1 C4 1 128\n",
                                "n 1 G#3, 1 80\n",
                                "n 0.1 C4 1 80\n",
                                "n 1 C4 nan 80\n",
                                "n 1 C4 1 80 RH 0 inf\n",
                                "n 0 A3 1 80 RH -5\n",
                                "n 1 D4 1 80 RH 0 1 foo\n",
                                "n 0 B#3 1 90\n",
                                "n 0 A#0 1 90 RH 10 8\n",
                                "n 2 109 1 80\n",
                                "key C unknown\n",
                                "tempo 0 -1\n",
                                "end 9000\n",
                                "vary 0 * main 56 0\n",
                                "vary 0 * LH 0 1\n",
                                "vary 0 * * +-1 0\n",
                                "pedal 1 128\n",
                                "include other.piano\n",
                                "piano 2\n",
                                "title a\ntitle b\n"})
            rejects([&] { f.load(bad + valid); }, "malformed score accepted");
        std::string dense;
        for (int i = 0; i < 513; ++i)
            dense += "soft 1 60\n";
        rejects([&] { f.load(dense + valid); }, "CC burst accepted");
        // 10.0005 ms becomes 153 MIDI ticks (9.96 ms) at 120 BPM and 7680 PPQ.
        Fixture edge;
        std::string timing = "n .00008 C4 1 80\n";
        for (int i = 0; i < 512; ++i)
            timing += "pedal .020081 0\n";
        const auto quantized = edge.load(timing);
        rejects([&] { saveMidi(quantized, edge.saved); }, "exported an unreadable MIDI burst");
        expect(!fs::exists(edge.saved), "invalid export left a file");
        rejects([&] { f.load("piano 1\n"); }, "empty music accepted");
        std::cout << "Score, revision, analysis, MIDI import/export and rejection tests passed\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
