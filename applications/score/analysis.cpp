#include "notation.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <iomanip>
#include <locale>
#include <map>
#include <set>
#include <sstream>
#include <utility>

namespace piano {
using std::string;
using std::string_view;
using std::vector;

using namespace notation;
namespace {
string quote(string_view value) {
    string s = "\"";
    for (char c : value) {
        switch (c) {
        case '"':
            s += "\\\"";
            break;
        case '\\':
            s += "\\\\";
            break;
        case '\n':
            s += "\\n";
            break;
        case '\r':
            s += "\\r";
            break;
        case '\t':
            s += "\\t";
            break;
        default:
            s += c;
        }
    }
    return s + "\"";
}
constexpr const char* names[] = {"C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"};

struct Bar {
    std::array<double, 12> weights{};
    std::map<int, int> melody; // 48 bins per quarter note, retain highest attack
    std::map<string_view, std::map<int, int>> byVoice;
    int count = 0, sumVelocity = 0, bass = 128;
};

struct SectionVoice {
    int notes = 0, velocity = 0;
};

// Save just the first occurrence of each rhythmic setting of an interval sequence.
// Even thousands of identical bars produce at most two references per voice/bar.
struct RhythmHistory {
    size_t first = 0, alternate = 0;
    std::map<vector<int>, size_t> firstByRhythm;
};
using EchoIndex = std::map<std::pair<string_view, vector<int>>, RhythmHistory>;
void voiceEchoReport(std::ostream& out, const Bar& bar, size_t number, EchoIndex& index) {
    out << ",\"voiceEchoes\":[";
    bool firstEntry = true;
    for (const auto& [voice, line] : bar.byVoice) {
        if (line.size() < 4)
            continue;
        vector<int> pitches, rhythm;
        for (auto [pos, pitch] : line) {
            pitches.push_back(pitch - line.begin()->second);
            rhythm.push_back(pos);
        }
        auto& history = index[{voice, std::move(pitches)}];
        auto [it, newRhythm] = history.firstByRhythm.emplace(std::move(rhythm), number);
        if (!history.first) {
            history.first = number;
            continue;
        }
        auto report = [&](size_t source) {
            if (!source)
                return;
            if (!firstEntry)
                out << ',';
            firstEntry = false;
            out << "{\"name\":" << quote(voice) << ",\"bar\":" << source << ",\"match\":\""
                << (source == it->second ? "exact" : "rhythmChanged") << "\"}";
        };
        report(history.first);
        if (!newRhythm)
            report(history.first == it->second ? history.alternate : it->second);
        else if (!history.alternate)
            history.alternate = number;
    }
    out << ']';
}

struct Voice {
    int count = 0, low = 108, high = 21;
    int minVelocity = 127, maxVelocity = 1;
    double velocity = 0, sumSquares = 0, delayMs = 0, gate = 0;
    std::map<int, double> held;
};

void pedalReport(std::ostream& out, const Score& score) {
    out << ",\"pedals\":[";
    for (int cc : controllers) {
        std::array<bool, 128> used{};
        int value = 0, count = 0, peak = 0;
        double last = 0, sum = 0, partial = 0, engaged = 0;
        auto accumulate = [&](double time) {
            sum += value * (time - last);
            if (value >= 64)
                engaged += time - last;
            if (cc != 66 && value > 0 && value < 127)
                partial += time - last;
            last = time;
        };
        for (const auto& e : score.events) {
            if (e.type != 2 || e.a != cc)
                continue;
            accumulate(e.seconds);
            value = e.b;
            used[value] = true;
            peak = std::max(peak, value);
            ++count;
        }
        accumulate(score.duration);
        if (cc != 64)
            out << ',';
        out << "{\"cc\":" << cc << ",\"events\":" << count
            << ",\"positions\":" << std::count(used.begin(), used.end(), true)
            << ",\"peak\":" << peak << ",\"meanPosition\":" << sum / score.duration
            << ",\"engagedSeconds\":" << engaged << ",\"intermediateSeconds\":" << partial << '}';
    }
    out << ']';
}

// Compare simultaneous outer attacks only. Long rests and single-voice passages
// are not enough evidence to infer voice leading between two points.
struct Outer {
    int bass = 128, top = -1;
    string_view bassVoice, topVoice;
    void include(const Note& n) {
        if (n.pitch < bass) {
            bass = n.pitch;
            bassVoice = n.voice;
        }
        if (n.pitch > top) {
            top = n.pitch;
            topVoice = n.voice;
        }
    }
};
void motionReport(std::ostream& out, const Notation& x) {
    constexpr int grid = 48;
    std::map<int, Outer> attacks;
    for (auto& n : x.notes)
        attacks[int(std::lround(n.beat * grid))].include(n);
    int similar = 0, contrary = 0, oblique = 0, parallel = 0;
    std::set<int> bars;
    Outer prev;
    int when = -grid * 128;
    for (auto& [t, now] : attacks) {
        if (now.bassVoice == now.topVoice) {
            prev = {};
            continue;
        }
        if (now.bassVoice == prev.bassVoice && now.topVoice == prev.topVoice &&
            t - when <= grid * x.barLength()) {
            const auto product = (now.bass - prev.bass) * (now.top - prev.top);
            if (product > 0) {
                ++similar;
                int interval = (now.top - now.bass) % 12;
                if ((interval == 0 || interval == 7) && interval == (prev.top - prev.bass) % 12) {
                    ++parallel;
                    bars.insert(1 + int(t / (grid * x.barLength())));
                }
            } else if (product < 0)
                ++contrary;
            else if (now.bass != prev.bass || now.top != prev.top)
                ++oblique;
        }
        prev = now;
        when = t;
    }
    out << ",\"outerMotion\":{\"similar\":" << similar << ",\"contrary\":" << contrary
        << ",\"oblique\":" << oblique << ",\"parallelPerfect\":" << parallel << ",\"parallelBars\":[";
    for (auto bar : bars) {
        if (bar != *bars.begin())
            out << ',';
        out << bar;
    }
    out << "]}";
}

bool inScale(int interval, bool minor) {
    static constexpr bool majorScale[] = {1, 0, 1, 0, 1, 1, 0, 1, 0, 1, 0, 1};
    static constexpr bool minorScale[] = {1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 0};
    return (minor ? minorScale : majorScale)[interval];
}

// Prefer economical templates. Report the fraction of weighted pitch-class mass
// explained separately, so a guess need not be interpreted as harmonic truth.
std::pair<string, double> harmony(const Bar& bar) {
    struct Shape {
        const char* suffix;
        int third, fifth, extra;
    };
    static constexpr Shape shapes[] = {
        {"", 4, 7, -1},     {"m", 3, 7, -1}, {"dim", 3, 6, -1},  {"aug", 4, 8, -1}, {"sus4", 5, 7, -1},
        {"sus2", 2, 7, -1}, {"7", 4, 7, 10}, {"maj7", 4, 7, 11}, {"m7", 3, 7, 10},  {"m7b5", 3, 6, 10},
        {"dim7", 3, 6, 9},  {"6", 4, 7, 9},  {"m6", 3, 7, 9}};
    double total = 0;
    int distinct = 0;
    for (double v : bar.weights) {
        total += v;
        if (v > 0)
            ++distinct;
    }
    if (distinct < 3)
        return {};
    string name;
    double best = 0, coverage = 0;
    for (int r = 0; r < 12; ++r) {
        auto fraction = [&](int semitones) { return bar.weights[(r + semitones) % 12] / total; };
        if (!fraction(0))
            continue;
        for (const auto& s : shapes) {
            if (!fraction(s.third) || !fraction(s.extra < 0 ? s.fifth : s.extra))
                continue;
            const auto covered =
                fraction(0) + fraction(s.third) + fraction(s.fifth) + (s.extra >= 0 ? fraction(s.extra) : 0);
            // A small bass prior breaks ambiguous sixth / seventh ties while
            // still allowing a stronger inverted chord to win.
            // Thirds already present weaken a suspension reading.
            const double conflict = (s.third == 2 || s.third == 5) ? fraction(3) + fraction(4) : 0;
            const auto fit = covered + .08 * fraction(0) + (bar.bass % 12 == r ? .025 : 0) -
                             (s.extra >= 0 ? .10 : 0) - .25 * conflict;
            if (fit > best) {
                best = fit;
                name = string(names[r]) + s.suffix;
                coverage = std::min(1., covered);
            }
        }
    }
    return {name, coverage};
}

// The string_view keys below borrow the voice names of the input notation.
// Keep this aggregate local to analyzeScore. Collect attacks in performed
// order while looking up bars and sections in written beats.
struct Findings {
    int lowV = 127, highV = 1, diatonic = 0;
    int peak = 0, pedalChanges = 0, warningCount = 0;
    double sustained = 0, slow = 1000, fast = 0;
    vector<string> warnings;
    std::map<string, Voice> voices;
    vector<std::map<string_view, SectionVoice>> sections;
    vector<Bar> bars;

    void warn(const string& message) {
        ++warningCount;
        if (warnings.size() < 64) warnings.push_back(message);
    }

    void inspectEvents(const Score& score);
    void inspectNotes(const Notation& x);
};

void Findings::inspectEvents(const Score& score) {
    const auto& x = *score.notation;
    int depressed = 0, sustain = 0;
    double lastPedal = 0;
    if (x.ignoredKeys)
        warn(std::to_string(x.ignoredKeys) + " out-of-range MIDI attacks ignored");
    if (x.retriggers)
        warn(std::to_string(x.retriggers) + " overlapping MIDI attacks merged onto one keyboard");
    if (x.changesIgnored)
        warn(std::to_string(x.changesIgnored) + " later MIDI key/meter changes ignored");
    for (const auto& e : score.events) {
        if (e.type == 0)
            --depressed;
        if (e.type == 1)
            peak = std::max(peak, ++depressed);
        if (e.type == 2 && e.a == 64) {
            if (sustain >= 64)
                sustained += e.seconds - lastPedal;
            lastPedal = e.seconds;
            sustain = e.b;
            ++pedalChanges;
        }
    }
    if (peak > 10)
        warn("more than ten keys depressed simultaneously");
}

void Findings::inspectNotes(const Notation& x) {
    const double barLength = x.barLength();
    for (const auto& t : x.tempo.changes()) {
        slow = std::min(slow, t.bpm);
        fast = std::max(fast, t.bpm);
    }
    sections.resize(x.sections.size());
    bars.resize(size_t(std::ceil(x.writtenLength / barLength - 1e-9)));
    std::array<double, 128> last;
    last.fill(-1);
    for (const auto& n : x.notes) {
        const auto i = size_t(std::floor(n.beat / barLength));
        const auto end = std::min(double(maxBeats), n.beat + n.length);
        const auto stop = std::max(i + 1, size_t(std::ceil(end / barLength - 1e-9)));
        check(stop <= maxBars, "notation exceeds bar limit");
        if (stop > bars.size())
            bars.resize(stop);
        auto& bar = bars[i];
        ++bar.count;
        bar.sumVelocity += n.velocity;
        const int pos = int(std::lround((n.beat - double(i) * barLength) * 48));
        auto& top = bar.melody[pos];
        top = std::max(top, n.pitch);
        auto& voiceTop = bar.byVoice[n.voice][pos];
        voiceTop = std::max(voiceTop, n.pitch);

        // Notes are in performed order. A negative delay can move a written
        // downbeat before the previous section's last strike in that ordering.
        auto boundary = std::upper_bound(x.sections.begin(), x.sections.end(), n.beat,
                                         [](double beat, const auto& s) { return beat < s.beat; });
        if (boundary != x.sections.begin()) {
            auto& part = sections[size_t(boundary - x.sections.begin() - 1)][n.voice];
            ++part.notes;
            part.velocity += n.velocity;
        }
        for (auto j = i; j < stop; ++j) {
            const auto overlap =
                std::min(end, (double(j) + 1) * barLength) - std::max(n.beat, double(j) * barLength);
            bars[j].weights[n.pitch % 12] += std::max(0., overlap) * n.velocity;
            if (overlap > 0)
                bars[j].bass = std::min(bars[j].bass, n.pitch);
        }
        lowV = std::min(lowV, n.velocity);
        highV = std::max(highV, n.velocity);
        if (x.tonic >= 0 && inScale((n.pitch - x.tonic) % 12, x.minor))
            ++diatonic;
        auto& v = voices[n.voice];
        ++v.count;
        v.low = std::min(v.low, n.pitch);
        v.high = std::max(v.high, n.pitch);
        v.velocity += n.velocity;
        v.sumSquares += n.velocity * n.velocity;
        v.minVelocity = std::min(v.minVelocity, n.velocity);
        v.maxVelocity = std::max(v.maxVelocity, n.velocity);
        v.delayMs += n.delayMs;
        v.gate += n.gate;
        std::erase_if(v.held, [&](auto& entry) { return entry.second <= n.on; });
        v.held[n.pitch] = n.off;
        auto partWarning = [&](const string& msg) {
            auto text = "bar " + std::to_string(i + 1) + " " + n.voice + ": " + msg;
            warn(n.line ? lineError(n.line, text) : text);
        };
        if (n.on - last[n.pitch] < .055)
            partWarning("same-key attacks less than 55 ms apart");
        last[n.pitch] = n.on;
        if (n.off - n.on < .025)
            partWarning("key duration under 25 ms");
        if (n.voice == "RH" || n.voice == "LH") {
            if (v.held.size() > 5)
                partWarning("more than five keys in one hand");
            if (v.held.rbegin()->first - v.held.begin()->first > 12)
                partWarning("hand span exceeds octave");
        }
    }
}

void voiceReport(std::ostream& out, const Findings& data, bool imported) {
    out << ",\"voices\":[";
    bool first = true;
    for (const auto& [name, v] : data.voices) {
        if (!first)
            out << ',';
        first = false;
        const double mean = v.velocity / v.count;
        out << "{\"name\":" << quote(name) << ",\"notes\":" << v.count << ",\"range\":[" << v.low << ','
            << v.high << "],\"meanVelocity\":" << mean << ",\"velocityRange\":[" << v.minVelocity << ','
            << v.maxVelocity << "],\"velocityStdDev\":" << std::sqrt(std::max(0., v.sumSquares / v.count - mean * mean))
            << ",\"meanGate\":";
        if (imported)
            out << "null,\"meanOffsetMs\":null";
        else
            out << v.gate / v.count << ",\"meanOffsetMs\":" << v.delayMs / v.count;
        out << '}';
    }
    out << ']';
}

void sectionReport(std::ostream& out, const Findings& data, const Score& score) {
    const auto& x = *score.notation;
    out << ",\"sections\":[";
    const auto starts = sectionTimes(score);
    for (size_t i = 0; i < x.sections.size(); ++i) {
        const auto& s = x.sections[i];
        if (i)
            out << ',';
        out << "{\"beat\":" << s.beat << ",\"name\":" << quote(s.label) << ",\"seconds\":" << starts[i]
            << ",\"voices\":[";
        bool first = true;
        for (const auto& [name, part] : data.sections[i]) {
            if (!first)
                out << ',';
            first = false;
            out << "{\"name\":" << quote(name) << ",\"notes\":" << part.notes
                << ",\"meanVelocity\":" << double(part.velocity) / part.notes << '}';
        }
        out << "]}";
    }
    out << ']';
}

void barReport(std::ostream& out, const vector<Bar>& bars) {
    out << ",\"bars\":[";
    std::map<vector<int>, size_t> motifs;
    EchoIndex voiceMotifs;
    for (size_t i = 0; i < bars.size(); ++i) {
        if (i)
            out << ',';
        const auto& b = bars[i];
        auto [chord, coverage] = harmony(b);
        out << "{\"bar\":" << i + 1 << ",\"notes\":" << b.count
            << ",\"bass\":" << (b.bass == 128 ? "null" : quote(names[b.bass % 12]))
            << ",\"chord\":" << (chord.empty() ? "null" : quote(chord)) << ",\"coverage\":" << coverage
            << ",\"velocity\":" << (b.count ? double(b.sumVelocity) / b.count : 0) << ",\"echoOf\":";
        size_t echo = 0;
        if (b.melody.size() >= 3) {
            vector<int> motif;
            for (auto [pos, p] : b.melody) {
                motif.push_back(pos);
                motif.push_back(p - b.melody.begin()->second);
            }
            auto [it, inserted] = motifs.emplace(std::move(motif), i + 1);
            if (!inserted)
                echo = it->second;
        }
        if (echo)
            out << echo;
        else
            out << "null";
        voiceEchoReport(out, b, i + 1, voiceMotifs);
        out << '}';
    }
    out << ']';
}
} // namespace

std::string analyzeScore(const Score& score) {
    check(score.notation && !score.notation->notes.empty(), "analysis needs a loaded score");
    const auto& x = *score.notation;
    const auto count = int(x.notes.size());
    Findings data;
    data.inspectEvents(score);
    data.inspectNotes(x);

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(8) << "{\"title\":" << quote(score.title) << ",\"seconds\":" << score.duration
        << ",\"notes\":" << count << ",\"meter\":\"" << x.numerator << '/' << x.denominator << "\",\"key\":";
    if (x.tonic < 0)
        out << "null";
    else
        out << quote((x.spelledTonic.empty() ? string(names[x.tonic]) : x.spelledTonic) +
                     (x.minor ? " minor" : " major"));
    out << ",\"tempoQpm\":[" << data.slow << ',' << data.fast << "],\"tempoChanges\":" << x.tempo.changes().size() - 1
        << ",\"velocity\":[" << data.lowV << ',' << data.highV << "],\"peakKeys\":" << data.peak
        << ",\"sustainRatio\":" << data.sustained / score.duration << ",\"sustainEvents\":" << data.pedalChanges
        << ",\"inScaleRatio\":";
    if (x.tonic >= 0)
        out << double(data.diatonic) / count;
    else
        out << "null";
    pedalReport(out, score);
    motionReport(out, x);
    voiceReport(out, data, x.imported);
    sectionReport(out, data, score);
    barReport(out, data.bars);
    out << ",\"warningCount\":" << data.warningCount << ",\"warnings\":[";
    for (size_t i = 0; i < data.warnings.size(); ++i) {
        if (i)
            out << ',';
        out << quote(data.warnings[i]);
    }
    out << "]}";
    return out.str();
}
} // namespace piano
