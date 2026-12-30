#include "notation.h"
#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <map>
#include <set>
#include <stdexcept>
#include <tuple>
#include <utility>

namespace piano::notation {
using std::string;
using std::string_view;
using std::vector;

namespace {
string_view trim(string_view s) {
    const auto first = s.find_first_not_of(" \r\t");
    if (first == s.npos)
        return {};
    return s.substr(first, s.find_last_not_of(" \r\t") + 1 - first);
}
string_view take(string_view& s) {
    const auto n = s.find_first_of(" \r\t");
    const auto item = s.substr(0, n);
    s = n == s.npos ? string_view{} : trim(s.substr(n));
    return item;
}
// A scalar is broadcast across a chord. Lists must match it exactly.
string_view takeVelocity(string_view& field, bool list, bool last) {
    if (!list)
        return field;
    const auto comma = field.find(',');
    check((comma == field.npos) == last, "expected one velocity per chord member");
    auto item = field.substr(0, comma);
    if (!last)
        field.remove_prefix(comma + 1);
    return item;
}
template <class T> T number(string_view s, T low, T high, string_view name) {
    if (s.starts_with('+') && !s.starts_with("+-"))
        s.remove_prefix(1);
    T v{};
    if (!s.empty()) {
        const auto result = std::from_chars(s.data(), s.data() + s.size(), v);
        if (result.ec == std::errc{} && result.ptr == s.data() + s.size() &&
            std::isfinite(static_cast<double>(v)) && v >= low && v <= high)
            return v;
    }
    throw std::runtime_error("invalid or out-of-range " + string(name));
}
int pitchClass(string_view s) {
    constexpr string_view letters = "C D EF G A B";
    check(s.size() == 1 || s.size() == 2, "expected pitch name, e.g. C, D#, Bb");
    const auto pos = letters.find(s[0]);
    check(pos != letters.npos && s[0] != ' ', "unknown pitch name");
    if (s.size() == 1)
        return int(pos);
    check(s[1] == '#' || s[1] == 'b', "expected accidental # or b");
    return int(pos) + (s[1] == '#' ? 1 : -1);
}
int pitch(string_view s) {
    check(!s.empty(), "empty chord member");
    if (s[0] >= '0' && s[0] <= '9')
        return number(s, 21, 108, "MIDI pitch");
    const int octave = number(s.substr(s.size() - 1), 0, 8, "octave");
    const int value = (octave + 1) * 12 + pitchClass(s.substr(0, s.size() - 1));
    check(value >= 21 && value <= 108, "key outside A0..C8");
    return value;
}
double timeAt(string_view s, double bar) {
    const auto colon = s.find(':');
    if (colon == s.npos)
        return number(s, 0., double(maxBeats), "beat");
    const int measure = number(s.substr(0, colon), 1, maxBars + 1, "bar");
    const auto beat = number(s.substr(colon + 1), 1., 1. + bar, "beat in bar");
    check(beat < 1. + bar, "beat beyond bar");
    const auto t = (measure - 1) * bar + beat - 1;
    check(t <= maxBeats, "beat limit exceeded");
    return t;
}

struct Edit {
    double begin, end;
    string voice;
    int transpose, velocity, line;
    double gate, delay;
    bool matched = false;
    int delta = 0; // change in velocity offset across a hairpin
};

double smooth(double phase) {
    return phase * phase * (3 - 2 * phase);
}

struct PedalPoint {
    double beat;
    int cc, value;
};

struct Sweep {
    double begin, end;
    int cc, from, to, line;
};

// Build bounded MIDI-compatible gestures before converting beats to seconds.
// A sweep owns its interval. Explicit points may agree with its endpoints.
void expandSweeps(vector<PedalPoint>& events, vector<Sweep>& sweeps) {
    if (sweeps.empty())
        return;
    std::sort(sweeps.begin(), sweeps.end(), [](const Sweep& a, const Sweep& b) {
        return std::tie(a.cc, a.begin) < std::tie(b.cc, b.begin);
    });
    std::map<std::pair<int, double>, int> points;
    for (auto& e : events) {
        auto [it, added] = points.emplace(std::make_pair(e.cc, e.beat), e.value);
        if (!added && it->second != e.value)
            it->second = -1;
    }
    const Sweep* last = nullptr;
    for (auto& s : sweeps) {
        bool adjacent = last && last->cc == s.cc && last->end == s.begin;
        if (last && last->cc == s.cc && (s.begin < last->end || (adjacent && last->to != s.from)))
            throw std::runtime_error(lineError(s.line, "overlapping or discontinuous pedal sweeps"));
        auto it = points.lower_bound({s.cc, s.begin});
        bool hasBegin = adjacent, hasEnd = false;
        while (it != points.end() && it->first.first == s.cc && it->first.second <= s.end) {
            if (it->first.second == s.begin && it->second == s.from)
                hasBegin = true;
            else if (it->first.second == s.end && it->second == s.to)
                hasEnd = true;
            else
                throw std::runtime_error(lineError(s.line, "explicit controller conflicts with sweep"));
            ++it;
        }
        int steps = std::clamp(int(std::ceil((s.end - s.begin) * 96)), 2, 192);
        auto emit = [&](double beat, int value) {
            if (events.size() >= maxControls)
                throw std::runtime_error(lineError(s.line, "controller limit exceeded"));
            events.push_back({beat, s.cc, value});
        };
        if (!hasBegin)
            emit(s.begin, s.from);
        int prev = s.from;
        for (int i = 1; i < steps; ++i) {
            double x = double(i) / steps;
            int value = int(std::lround(s.from + smooth(x) * (s.to - s.from)));
            if (value != prev && value != s.to)
                emit(s.begin + x * (s.end - s.begin), value);
            prev = value;
        }
        if (!hasEnd)
            emit(s.end, s.to);
        last = &s;
    }
}

// Apply expression in written order. Delay is in milliseconds and the gate
// stretches the beat interval before tempo conversion.
void prepareNotes(Notation& x, const std::map<string, double>& gains, vector<Edit>& edits) {
    std::set<string> voices;
    for (auto& note : x.notes) {
        voices.insert(note.voice);
        check(voices.size() <= 64, "more than 64 voices");
        if (auto g = gains.find(note.voice); !note.fixedVelocity && g != gains.end()) {
            note.velocity = int(std::lround(g->second * note.velocity));
            note.scaledVelocity = g->second != 1.;
        }
        for (auto& e : edits) {
            if (note.beat >= e.begin && note.beat < e.end && (note.voice == e.voice || e.voice == "*")) {
                e.matched = true;
                note.pitch += e.transpose;
                if (!note.fixedVelocity) {
                    const double phase = (note.beat - e.begin) / (e.end - e.begin);
                    note.velocity += int(std::lround(e.velocity + e.delta * smooth(phase)));
                    note.scaledVelocity |= e.velocity != 0 || e.delta != 0;
                }
                note.gate *= e.gate;
                note.delayMs += e.delay;
            }
        }
        if (note.velocity < 1 || note.velocity > 127 || note.pitch < 21 || note.pitch > 108 ||
            note.gate < .01 || note.gate > 2 || std::abs(note.delayMs) > 500)
            throw std::runtime_error(lineError(note.line, "voice or edit pushed note outside range"));
        note.on = x.tempo.seconds(note.beat) + note.delayMs / 1000;
        note.off = x.tempo.seconds(note.beat + note.gate * note.length) + note.delayMs / 1000;
        x.writtenLength = std::max(x.writtenLength, note.beat + note.length);
        if (note.on < 0 || note.off - note.on < .001 || note.off > maxSeconds)
            throw std::runtime_error(
                lineError(note.line, "negative onset, duration below 1 ms or beyond 1 hour"));
    }
    for (auto& e : edits)
        if (!e.matched)
            throw std::runtime_error(lineError(e.line, "edit matched no notes"));
}

void emitNotes(Score& out, Notation& x) {
    std::stable_sort(x.notes.begin(), x.notes.end(), [](auto& a, auto& b) { return a.on < b.on; });
    std::array<Note*, 128> last{};
    for (auto& n : x.notes) {
        auto& prev = last[n.pitch];
        if (prev && prev->off > n.on) {
            if (prev->off - n.on > 1e-8)
                throw std::runtime_error(
                    lineError(n.line, "same key still held from line " + std::to_string(prev->line)));
            prev->off = n.on;
        }
        prev = &n;
    }
    // Pedals already in the sequence. Exact ties follow the controls, then release before restrike.
    for (auto& n : x.notes) {
        out.events.push_back({n.on, 1, n.pitch, n.velocity});
        out.events.push_back({n.off, 0, n.pitch, n.releaseVelocity});
    }
    std::stable_sort(out.events.begin(), out.events.end(),
                     [](auto& a, auto& b) { return a.seconds < b.seconds; });
}

} // namespace

// Files describe data only. There are no expressions, macros or include paths.
void readText(string_view text, Score& out, Notation& x) {
    check(validText(text), "score must be plain UTF-8");
    const auto* source = text.data();
    if (text.starts_with("\xef\xbb\xbf"))
        text.remove_prefix(3);
    std::map<string, double> gains;
    vector<Edit> edits;
    vector<Sweep> sweeps;
    vector<PedalPoint> pedals;
    std::set<string> single;
    vector<Tempo> tempos;
    double speed = 1, endBeat = 0;
    int line = 0;
    bool timed = false;
    while (!text.empty()) {
        ++line;
        const auto next = text.find('\n');
        auto row = trim(text.substr(0, next));
        text = next == text.npos ? string_view{} : text.substr(next + 1);
        if (row.empty() || row[0] == '#')
            continue;
        try {
            check(row.size() <= 4096, "line longer than 4096 bytes");
            const auto cmd = take(row);
            auto once = [&] { check(single.emplace(cmd).second, "duplicate header field"); };
            auto time = [&] {
                timed = true;
                return timeAt(take(row), x.barLength());
            };
            auto label = [&] {
                check(!row.empty() && row.size() <= 256, "expected label up to 256 bytes");
                string value(row);
                row = {};
                return value;
            };
            auto voice = [&] {
                const auto name = take(row);
                check(!name.empty() && name.size() <= 48 && name != "*", "invalid voice name");
                return string(name);
            };
            if (cmd == "piano") {
                once();
                check(take(row) == "1", "unknown score version");
            } else if (cmd == "title") {
                once();
                out.title = label();
            } else if (cmd == "meter") {
                once();
                check(!timed, "meter must precede time positions");
                const auto fraction = take(row);
                const auto slash = fraction.find('/');
                check(slash != fraction.npos, "expected meter like 4/4");
                x.numerator = number(fraction.substr(0, slash), 1, 32, "meter numerator");
                x.denominator = number(fraction.substr(slash + 1), 1, 32, "meter denominator");
                check(std::has_single_bit(unsigned(x.denominator)), "meter denominator must be power of two");
            } else if (cmd == "key") {
                once();
                x.spelledTonic = take(row);
                x.tonic = (pitchClass(x.spelledTonic) + 12) % 12;
                const auto mode = take(row);
                check(mode == "major" || mode == "minor", "key must be major or minor");
                x.minor = mode == "minor";
            } else if (cmd == "speed") {
                once();
                speed = number(take(row), minSpeed, maxSpeed, "tempo multiplier");
            } else if (cmd == "voice") {
                auto name = voice();
                auto gain = number(take(row), 0.01, 4., "velocity multiplier");
                check(gains.emplace(name, gain).second && gains.size() <= 64,
                      "duplicate or too many voice settings");
            } else if (cmd == "section") {
                check(x.sections.size() < 4096, "too many sections");
                x.sections.push_back({time(), label()});
            } else if (cmd == "tempo") {
                check(tempos.size() < 32768, "too many tempo changes");
                tempos.push_back({time(), number(take(row), 10., 500., "quarter notes per minute")});
            } else if (cmd == "end") {
                once();
                endBeat = time();
            } else if (cmd == "n") {
                auto start = time();
                auto chord = take(row);
                const double length = number(take(row), 0.001, double(maxBeats), "note length");
                auto velocities = take(row);
                check(!velocities.empty(), "missing velocity");
                const auto offset = std::uint32_t(velocities.data() - source);
                const bool list = velocities.find(',') != velocities.npos;
                string name = row.empty() ? "main" : voice();
                auto delay = row.empty() ? 0 : number(take(row), -500., 500., "delay (ms)");
                auto gate = row.empty() ? 1 : number(take(row), 0.01, 2., "gate");
                int lift = 0;
                if (!row.empty()) {
                    const auto field = take(row);
                    check(field.starts_with("lift=") && field.find_first_not_of("0123456789", 5) == field.npos,
                          "expected lift=0..127 after gate");
                    lift = number(field.substr(5), 0, 127, "release velocity");
                }
                while (true) {
                    const auto comma = chord.find(',');
                    check(x.notes.size() < maxNotes, "note limit exceeded");
                    auto item = takeVelocity(velocities, list, comma == chord.npos);
                    const bool absolute = item.starts_with('=');
                    if (absolute)
                        item.remove_prefix(1);
                    int velocity = number(item, 1, 127, "velocity");
                    x.notes.push_back(
                        {start, length, pitch(chord.substr(0, comma)), velocity, name, delay, gate, line});
                    x.notes.back().velocityOffset = offset;
                    x.notes.back().fixedVelocity = absolute;
                    x.notes.back().releaseVelocity = lift;
                    if (comma == chord.npos)
                        break;
                    chord.remove_prefix(comma + 1);
                }
            } else if (cmd == "pedal" || cmd == "soft" || cmd == "sostenuto") {
                check(pedals.size() < maxControls, "controller limit exceeded");
                const int cc = cmd == "pedal" ? 64 : cmd == "soft" ? 67 : 66;
                pedals.push_back({time(), cc, number(take(row), 0, 127, "pedal position")});
            } else if (cmd == "sweep") {
                check(sweeps.size() < maxControls, "too many pedal sweeps");
                auto kind = take(row);
                check(kind == "pedal" || kind == "soft", "sweep needs pedal or soft");
                double begin = time();
                double end = time();
                check(end > begin, "empty pedal sweep");
                int from = number(take(row), 0, 127, "initial position");
                int to = number(take(row), 0, 127, "final position");
                check(from != to, "constant sweep, use one pedal position");
                sweeps.push_back({begin, end, kind == "pedal" ? 64 : 67, from, to, line});
            } else if (cmd == "hairpin") {
                check(edits.size() < 128, "more than 128 edits");
                double begin = time();
                double end = time();
                check(end > begin, "empty hairpin");
                auto name = take(row);
                check(!name.empty() && name.size() <= 48, "missing or invalid hairpin voice");
                int from = number(take(row), -126, 126, "initial velocity offset");
                int to = number(take(row), -126, 126, "final velocity offset");
                edits.push_back({begin, end, string(name), 0, from, line, 1., 0., false, to - from});
            } else if (cmd == "vary") {
                check(edits.size() < 128, "more than 128 edits");
                auto begin = time();
                auto stop = take(row);
                auto end = stop == "*" ? maxBeats + 1. : timeAt(stop, x.barLength());
                check(end > begin, "edit interval must have positive length");
                auto name = take(row);
                check(!name.empty() && name.size() <= 48, "missing or invalid edit voice");
                auto transpose = number(take(row), -87, 87, "semitones");
                auto velocity = number(take(row), -126, 126, "velocity delta");
                auto gate = row.empty() ? 1. : number(take(row), 0.01, 2., "gate multiplier");
                auto delay = row.empty() ? 0. : number(take(row), -500., 500., "delay delta (ms)");
                edits.push_back({begin, end, string(name), transpose, velocity, line, gate, delay});
            } else
                throw std::runtime_error("unknown score command");
            check(row.empty(), "unexpected trailing field");
        } catch (const std::runtime_error& e) {
            throw std::runtime_error(lineError(line, e.what()));
        }
    }
    expandSweeps(pedals, sweeps);
    x.tempo = TempoMap(std::move(tempos), speed);
    out.duration = x.tempo.seconds(endBeat);
    x.writtenLength = endBeat;
    out.events.reserve(pedals.size() + x.notes.size() * 2);
    for (const auto& p : pedals) {
        x.writtenLength = std::max(x.writtenLength, p.beat);
        out.events.push_back({x.tempo.seconds(p.beat), 2, p.cc, p.value});
    }
    prepareNotes(x, gains, edits);
    emitNotes(out, x);
}

void requireTextSource(const Score& score) {
    check(canSavePiano(score), "a .piano source is required, use MIDI export for MIDI input");
}

string encodeText(const Score& score) {
    requireTextSource(score);
    const auto& x = *score.notation;
    const string_view source = *x.source;
    // Restore source order. Chord members share an onset, so both stable
    // sorts preserve their written order even if pitches are not ascending.
    vector<const Note*> ordered;
    ordered.reserve(x.notes.size());
    for (const auto& n : x.notes) {
        check(n.eventIndex < score.events.size() && score.events[n.eventIndex].b == n.velocity,
              "velocity does not match notation");
        ordered.push_back(&n);
    }
    std::stable_sort(ordered.begin(), ordered.end(), [](const Note* a, const Note* b) {
        return a->velocityOffset < b->velocityOffset;
    });
    string output;
    output.reserve(source.size());
    size_t cursor = 0;
    for (size_t i = 0; i < ordered.size();) {
        size_t start = i, offset = ordered[i]->velocityOffset;
        bool changed = false;
        do {
            changed |= ordered[i]->velocity != ordered[i]->originalVelocity;
            ++i;
        } while (i < ordered.size() && ordered[i]->velocityOffset == offset);
        if (!changed)
            continue;
        output += source.substr(cursor, offset - cursor);
        auto field = source.substr(offset, source.find_first_of(" \t\r\n", offset) - offset);
        cursor = offset + field.size();
        const bool list = field.find(',') != field.npos;
        for (size_t j = start; j < i; ++j) {
            if (j != start)
                output += ',';
            const auto& n = *ordered[j];
            auto raw = takeVelocity(field, list, j + 1 == i);
            if (n.velocity == n.originalVelocity) {
                output += raw;
            } else {
                // A gain can skip integers and a hairpin may put an inverse
                // outside 1..127. Encode the exact performed value in that case.
                if (n.fixedVelocity || n.scaledVelocity)
                    output += '=';
                output += std::to_string(n.velocity);
            }
        }
        check(output.size() <= maxBytes, "edited score exceeds 8 MiB");
    }
    output += source.substr(cursor);
    check(output.size() <= maxBytes, "edited score exceeds 8 MiB");
    // Expanding a single value to a list can exceed the parser's line limit.
    string_view text = output;
    if (text.starts_with("\xef\xbb\xbf"))
        text.remove_prefix(3);
    while (!text.empty()) {
        auto end = text.find('\n');
        auto row = trim(text.substr(0, end));
        check(row.starts_with('#') || row.size() <= 4096, "edited line longer than 4096 bytes");
        if (end == text.npos)
            break;
        text.remove_prefix(end + 1);
    }
    return output;
}
} // namespace piano::notation
