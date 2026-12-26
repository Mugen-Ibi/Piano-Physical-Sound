#include "score/score.h"

#include <algorithm>
#include <array>
#include <bit>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iomanip>
#include <locale>
#include <map>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string_view>
#include <tuple>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace piano {
using std::string;
using std::string_view;
using std::vector;

// A beat is always a quarter note. Keep written and performed timing distinct.
struct Notation {
    struct Note {
        double beat, length;
        int pitch, velocity;
        string voice;
        double delayMs = 0, gate = 1;
        int line = 0;
        double on = 0, off = 0;
        std::uint32_t eventIndex = 0, velocityOffset = 0;
        int originalVelocity = 0;
        bool fixedVelocity = false, scaledVelocity = false;
    };
    struct Tempo {
        double beat, bpm, seconds = 0;
    };
    struct Marker {
        double beat;
        string label;
    };
    vector<Note> notes;
    vector<Tempo> tempos;
    vector<Marker> sections;
    std::shared_ptr<const string> source;
    int numerator = 4, denominator = 4;
    int tonic = -1;
    string spelledTonic;
    double writtenLength = 0;
    bool minor = false, imported = false;
    int ignoredKeys = 0, retriggers = 0, changesIgnored = 0;
    double barLength() const { return numerator * 4.0 / denominator; }

    const Tempo& at(double beat) const {
        const auto it = std::upper_bound(tempos.begin(), tempos.end(), beat,
                                         [](double b, const Tempo& t) { return b < t.beat; });
        return it == tempos.begin() ? *it : *std::prev(it);
    }
    double seconds(double beat) const {
        const auto& t = at(beat);
        return t.seconds + (beat - t.beat) * 60 / t.bpm;
    }
    double beats(double seconds) const {
        const auto it = std::upper_bound(tempos.begin(), tempos.end(), seconds,
                                         [](double s, const Tempo& t) { return s < t.seconds; });
        const auto& t = it == tempos.begin() ? *it : *std::prev(it);
        return t.beat + (seconds - t.seconds) * t.bpm / 60;
    }
};

namespace {
constexpr int maxSeconds = 3600, maxBeats = 32768, maxBars = 16384;
constexpr size_t maxNotes = 100000, maxControls = 100000, maxBytes = 8 * 1024 * 1024;
constexpr int controllers[] = {64, 66, 67};
using Note = Notation::Note;
using Tempo = Notation::Tempo;

void check(bool ok, string_view message) {
    if (!ok)
        throw std::runtime_error(string(message));
}
string lineError(int line, string_view msg) {
    return "line " + std::to_string(line) + ": " + string(msg);
}
bool pedal(int cc) {
    return cc == 64 || cc == 66 || cc == 67;
}

// Accept scalar UTF-8 only, without embedded NULs, ESC or other terminal controls.
bool validText(string_view text) {
    for (size_t i = 0; i < text.size();) {
        const auto c = static_cast<unsigned char>(text[i++]);
        if (c < 128) {
            if ((c < 32 && c != '\r' && c != '\n' && c != '\t') || c == 127)
                return false;
            continue;
        }
        if (c < 0xC2 || c > 0xF4)
            return false;
        const size_t count = c < 0xE0 ? 1 : c < 0xF0 ? 2 : 3;
        if (count > text.size() - i)
            return false;
        int value = c & (0x3F >> count);
        for (size_t j = 0; j < count; ++j) {
            const auto next = static_cast<unsigned char>(text[i++]);
            if ((next & 0xC0) != 0x80)
                return false;
            value = (value << 6) | (next & 63);
        }
        if ((count == 2 && value < 0x800) || (count == 3 && value < 0x10000) ||
            (value >= 0xD800 && value <= 0xDFFF) || value > 0x10FFFF)
            return false;
    }
    return true;
}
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

void setTempos(Notation& x, double speed = 1.) {
    auto raw = std::move(x.tempos);
    x.tempos.clear();
    std::stable_sort(raw.begin(), raw.end(), [](auto& a, auto& b) { return a.beat < b.beat; });
    x.tempos.push_back({0, 120 * speed});
    for (auto t : raw) {
        t.bpm *= speed;
        check(t.bpm >= 60000000. / 0xffffff && t.bpm <= 1000, "tempo out of supported range");
        t.seconds = x.seconds(t.beat);
        if (t.beat == x.tempos.back().beat)
            x.tempos.back() = t;
        else
            x.tempos.push_back(t);
    }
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

struct Sweep {
    double begin, end;
    int cc, from, to, line;
};

// Build bounded MIDI-compatible gestures before converting beats to seconds.
// A sweep owns its interval. Explicit points may agree with its endpoints.
void expandSweeps(vector<Event>& events, vector<Sweep>& sweeps) {
    if (sweeps.empty())
        return;
    std::sort(sweeps.begin(), sweeps.end(), [](const Sweep& a, const Sweep& b) {
        return std::tie(a.cc, a.begin) < std::tie(b.cc, b.begin);
    });
    std::map<std::pair<int, double>, int> points;
    for (auto& e : events) {
        auto [it, added] = points.emplace(std::make_pair(e.a, e.seconds), e.b);
        if (!added && it->second != e.b)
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
            events.push_back({beat, 2, s.cc, value});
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

// Files describe data only. There are no expressions, macros or include paths.
void readText(string_view text, Score& out, Notation& x) {
    check(validText(text), "score must be plain UTF-8");
    const auto* source = text.data();
    if (text.starts_with("\xef\xbb\xbf"))
        text.remove_prefix(3);
    std::map<string, double> gains;
    vector<Edit> edits;
    vector<Sweep> sweeps;
    std::set<string> single;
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
                speed = number(take(row), 0.25, 4., "tempo multiplier");
            } else if (cmd == "voice") {
                auto name = voice();
                auto gain = number(take(row), 0.01, 4., "velocity multiplier");
                check(gains.emplace(name, gain).second && gains.size() <= 64,
                      "duplicate or too many voice settings");
            } else if (cmd == "section") {
                check(x.sections.size() < 4096, "too many sections");
                x.sections.push_back({time(), label()});
            } else if (cmd == "tempo") {
                check(x.tempos.size() < 32768, "too many tempo changes");
                x.tempos.push_back({time(), number(take(row), 10., 500., "quarter notes per minute")});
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
                    if (comma == chord.npos)
                        break;
                    chord.remove_prefix(comma + 1);
                }
            } else if (cmd == "pedal" || cmd == "soft" || cmd == "sostenuto") {
                check(out.events.size() < maxControls, "controller limit exceeded");
                const int cc = cmd == "pedal" ? 64 : cmd == "soft" ? 67 : 66;
                out.events.push_back({time(), 2, cc, number(take(row), 0, 127, "pedal position")});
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
    expandSweeps(out.events, sweeps);
    setTempos(x, speed);
    out.duration = x.seconds(endBeat);
    x.writtenLength = endBeat;
    for (auto& ev : out.events) {
        x.writtenLength = std::max(x.writtenLength, ev.seconds);
        ev.seconds = x.seconds(ev.seconds);
    }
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
        note.on = x.seconds(note.beat) + note.delayMs / 1000;
        note.off = x.seconds(note.beat + note.gate * note.length) + note.delayMs / 1000;
        x.writtenLength = std::max(x.writtenLength, note.beat + note.length);
        if (note.on < 0 || note.off - note.on < .001 || note.off > maxSeconds)
            throw std::runtime_error(
                lineError(note.line, "negative onset, duration below 1 ms or beyond 1 hour"));
    }
    for (auto& e : edits)
        if (!e.matched)
            throw std::runtime_error(lineError(e.line, "edit matched no notes"));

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
        out.events.push_back({n.off, 0, n.pitch, 0});
    }
    std::stable_sort(out.events.begin(), out.events.end(),
                     [](auto& a, auto& b) { return a.seconds < b.seconds; });
}

// A chunk owns its own parse boundary, even when a nested length field is hostile.
struct Reader {
    string_view bytes;
    string_view pop(size_t n) {
        check(n <= bytes.size(), "truncated MIDI data");
        auto p = bytes.substr(0, n);
        bytes.remove_prefix(n);
        return p;
    }
    int byte() { return static_cast<unsigned char>(pop(1)[0]); }
    int u16() {
        int high = byte();
        return (high << 8) | byte();
    }
    Reader chunk(string_view tag) {
        check(pop(4) == tag, "expected MThd or MTrk MIDI chunk");
        auto high = size_t(u16());
        return {pop((high << 16) | size_t(u16()))};
    }
    int vlq() {
        int value = 0;
        for (int i = 0; i < 4; ++i) {
            int b = byte();
            value = (value << 7) | (b & 127);
            if (b < 128)
                return value;
        }
        throw std::runtime_error("MIDI variable-length quantity exceeds four bytes");
    }
};

void readMidi(string_view data, Score& out, Notation& x) {
    x.imported = true;
    Reader file{data};
    auto header = file.chunk("MThd");
    const int format = header.u16(), tracks = header.u16(), ppq = header.u16();
    check((format == 0 && tracks == 1) || (format == 1 && tracks >= 1 && tracks <= 512),
          "expected MIDI format 0/1 with 1..512 tracks");
    check(ppq && ppq < 32768, "MIDI requires PPQ timing (no SMPTE)");

    struct Msg {
        double beat;
        int type, channel, a, b;
    };
    vector<Msg> raw;
    double finalBeat = 0;
    for (int track = 0; track < tracks; ++track) {
        auto chunk = file.chunk("MTrk");
        int running = 0;
        std::uint64_t ticks = 0;
        bool ended = false;
        while (!chunk.bytes.empty()) {
            ticks += chunk.vlq();
            const double beat = double(ticks) / ppq;
            check(beat <= maxBeats, "MIDI beat limit exceeded");
            int status = chunk.byte();
            if (status == 0xFF) {
                running = 0;
                const int meta = chunk.byte();
                Reader payload{chunk.pop(chunk.vlq())};
                const auto len = payload.bytes.size();
                if (meta == 0x2F) {
                    check(!len && chunk.bytes.empty(), "invalid MIDI end of track");
                    finalBeat = std::max(finalBeat, beat);
                    ended = true;
                } else if (meta == 0x51) {
                    check(len == 3 && x.tempos.size() < 32768, "invalid or excessive MIDI tempo events");
                    int us = payload.u16() * 256;
                    us += payload.byte();
                    check(us >= 60000, "invalid MIDI tempo");
                    x.tempos.push_back({beat, 60000000. / us});
                } else if (meta == 0x58) {
                    check(len == 4, "bad MIDI meter");
                    const int num = payload.byte(), power = payload.byte();
                    check(num >= 1 && power <= 5, "unsupported MIDI meter");
                    if (ticks == 0) {
                        x.numerator = num;
                        x.denominator = 1 << power;
                    } else
                        ++x.changesIgnored;
                } else if (meta == 0x59) {
                    check(len == 2, "bad MIDI key");
                    const int fifths = static_cast<std::int8_t>(payload.byte()), mode = payload.byte();
                    check(std::abs(fifths) <= 7 && mode <= 1, "invalid MIDI key signature");
                    if (ticks == 0) {
                        x.minor = mode != 0;
                        x.tonic = (7 * fifths + 60 + 9 * mode) % 12;
                    } else
                        ++x.changesIgnored;
                } else if ((meta == 3 || meta == 6) && len && len <= 256 && validText(payload.bytes) &&
                           payload.bytes.find_first_of("\r\n\t") == string::npos) {
                    if (meta == 3 && out.title.empty())
                        out.title = payload.bytes;
                    if (meta == 6 && x.sections.size() < 4096)
                        x.sections.push_back({beat, string(payload.bytes)});
                }
            } else if (status == 0xF0 || status == 0xF7) {
                running = 0;
                chunk.pop(chunk.vlq()); // Never forward SysEx.
            } else {
                check(status < 0xF0, "invalid MIDI status");
                int a = status;
                if (status >= 128) {
                    running = status;
                    a = chunk.byte();
                }
                check(running >= 128 && a < 128, "invalid MIDI running status or data");
                const int kind = running >> 4;
                const int b = (kind == 12 || kind == 13) ? 0 : chunk.byte();
                check(b < 128, "invalid MIDI data byte");
                if (kind == 8 || kind == 9) {
                    if (a < 21 || a > 108) {
                        if (kind == 9 && b)
                            ++x.ignoredKeys;
                        continue;
                    }
                    raw.push_back({beat, int(kind == 9 && b != 0), running & 15, a, b});
                } else if (kind == 11 && pedal(a))
                    raw.push_back({beat, 2, running & 15, a, b});
                check(raw.size() <= 2 * maxNotes + maxControls, "MIDI event limit exceeded");
            }
        }
        check(ended, "missing MIDI end of track");
    }
    check(file.bytes.empty(), "unexpected trailing MIDI data");
    setTempos(x);
    x.writtenLength = finalBeat;
    out.duration = x.seconds(finalBeat);
    std::stable_sort(raw.begin(), raw.end(), [](auto& a, auto& b) { return a.beat < b.beat; });

    // Merge channels onto one keyboard. Retrigger a depressed key immediately,
    // then release only after all corresponding note-offs have arrived.
    std::array<std::array<int, 128>, 16> held{};
    std::array<int, 128> active{};
    std::array<size_t, 128> last{};
    auto release = [&](int p, double beat) {
        auto& note = x.notes[last[p]];
        note.length = beat - note.beat;
        note.off = x.seconds(beat);
        out.events.push_back({note.off, 0, p, 0});
    };
    size_t ccCount = 0;
    for (auto msg : raw) {
        const auto [beat, type, ch, a, b] = msg;
        const double sec = x.seconds(beat);
        if (type == 2) {
            check(++ccCount <= maxControls, "MIDI pedal limit exceeded");
            out.events.push_back({sec, 2, a, b});
        } else if (type == 1) {
            check(x.notes.size() < maxNotes, "MIDI note limit exceeded");
            if (active[a]++) {
                ++x.retriggers;
                release(a, beat);
            }
            ++held[ch][a];
            last[a] = x.notes.size();
            x.notes.push_back({beat, 0, a, b, "ch" + std::to_string(ch + 1), 0, 1, 0, sec, 0});
            out.events.push_back({sec, 1, a, b});
        } else if (held[ch][a]) {
            --held[ch][a];
            if (--active[a] == 0)
                release(a, beat);
        }
    }
    for (int key = 21; key <= 108; ++key)
        check(!active[key], "MIDI note has no matching release");
}

string extension(const std::filesystem::path& path) {
#ifdef _WIN32
    const auto& s = path.native();
    check(!s.starts_with(L"\\\\") && !s.starts_with(L"//") &&
              s.find(L':', path.root_name().native().size()) == s.npos && s.find(L'\0') == s.npos,
          "expected local file, no alternate streams");
#endif
    auto ext = path.extension().u8string();
    string result(ext.begin(), ext.end());
    for (auto& c : result)
        if (c >= 'A' && c <= 'Z')
            c = char(c - 'A' + 'a');
    return result;
}

void writeExclusive(const std::filesystem::path& path, const string& data) {
#ifdef _WIN32
    HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE | DELETE, 0, nullptr, CREATE_NEW,
                           FILE_ATTRIBUTE_NORMAL, nullptr);
    check(h != INVALID_HANDLE_VALUE, "cannot create output (existing or inaccessible file)");
    DWORD written = 0;
    bool ok = GetFileType(h) == FILE_TYPE_DISK &&
              WriteFile(h, data.data(), DWORD(data.size()), &written, nullptr) && written == data.size() &&
              FlushFileBuffers(h);
    if (!ok) {
        FILE_DISPOSITION_INFO drop{TRUE};
        SetFileInformationByHandle(h, FileDispositionInfo, &drop, sizeof(drop));
    }
    if (!CloseHandle(h))
        ok = false;
#else
    auto* f = std::fopen(path.c_str(), "wbx");
    check(f != nullptr, "cannot create output (existing or inaccessible file)");
    bool ok = std::fwrite(data.data(), 1, data.size(), f) == data.size();
    if (std::fclose(f))
        ok = false;
#endif
    check(ok, "failed to finish output (partial file possible)");
}

void appendVlq(string& track, int v) {
    check(v >= 0 && v <= 0xfffffff, "MIDI delta exceeds four bytes");
    for (int shift = 21; shift > 0; shift -= 7)
        if (v >> shift)
            track += char(128 | ((v >> shift) & 127));
    track += char(v & 127);
}
string be(int value, int bytes) {
    string result;
    while (bytes--)
        result += char((value >> (bytes * 8)) & 255);
    return result;
}

} // namespace

Score loadScore(const std::filesystem::path& path) {
    const auto ext = extension(path);
    check(ext == ".piano" || ext == ".mid" || ext == ".midi", "expected .piano/.mid/.midi");
    std::error_code ec;
    check(std::filesystem::is_regular_file(path, ec), "score must be a readable regular file");
    auto size = std::filesystem::file_size(path, ec);
    check(!ec && size > 0 && size <= maxBytes, "missing, empty or oversized score (8 MiB max)");
    std::ifstream file(path, std::ios::binary);
    string data(size_t(size), '\0');
    check(bool(file.read(data.data(), std::streamsize(size))) && file.peek() == EOF,
          "cannot read stable score");
    Score out;
    auto x = std::make_shared<Notation>();
    if (ext == ".piano") {
        readText(data, out, *x);
        x->source = std::make_shared<const string>(std::move(data));
    } else
        readMidi(data, out, *x);
    check(!x->notes.empty(), "no piano notes");
    out.duration = std::max(out.duration, out.events.back().seconds);
    const auto beats = x->beats(out.duration);
    check(out.duration > 0 && out.duration <= maxSeconds && beats <= maxBeats + 1e-8 &&
              x->writtenLength <= maxBeats + 1e-8 &&
              std::max(beats, x->writtenLength) <= maxBars * x->barLength() + 1e-8,
          "invalid or overlong score");
    check(x->tempos.back().seconds <= out.duration + 1e-8, "tempo change after end of score");
    std::stable_sort(x->sections.begin(), x->sections.end(),
                     [](auto& a, auto& b) { return a.beat < b.beat; });
    if (!x->sections.empty())
        check(x->sections.back().beat <= beats + 1e-8, "section after end of score");

    std::array<int, 128> pedals{};
    size_t strike = 0;
    for (size_t i = 0; i < out.events.size(); ++i) {
        const auto& e = out.events[i];
        // Both parsers preserve attack order, including simultaneous strikes.
        if (e.type == 1) {
            check(strike < x->notes.size(), "missing note for attack");
            auto& n = x->notes[strike++];
            check(n.pitch == e.a && n.on == e.seconds && n.velocity == e.b, "inconsistent attack order");
            n.eventIndex = std::uint32_t(i);
            n.originalVelocity = n.velocity;
        }
        if (e.type == 2)
            pedals[e.a] = e.b;
        if (i >= 512)
            check(e.seconds - out.events[i - 512].seconds >= 0.01, "event burst exceeds 512 per 10 ms");
    }
    check(strike == x->notes.size(), "missing attack for note");
    for (int cc : controllers)
        if (pedals[cc])
            out.events.push_back({out.duration, 2, cc, 0});
    out.notation = std::move(x);
    return out;
}

void setNoteVelocity(Score& score, size_t eventIndex, int velocity) {
    check(velocity >= 1 && velocity <= 127, "velocity must be in 1..127");
    check(score.notation && eventIndex < score.events.size() && score.events[eventIndex].type == 1,
          "expected a strike event in a loaded score");
    auto& e = score.events[eventIndex];
    const auto& notes = score.notation->notes;
    auto it = std::lower_bound(notes.begin(), notes.end(), eventIndex,
                               [](const Note& n, size_t i) { return n.eventIndex < i; });
    check(it != notes.end() && it->eventIndex == eventIndex && it->pitch == e.a && it->on == e.seconds &&
              it->velocity == e.b,
          "attack does not match notation");
    if (e.b == velocity)
        return;
    const auto index = size_t(it - notes.begin());
    if (score.notation.use_count() > 1)
        score.notation = std::make_shared<Notation>(*score.notation);
    score.notation->notes[index].velocity = velocity;
    e.b = velocity;
}

bool canSavePiano(const Score& score) {
    return score.notation && score.notation->source;
}

void savePiano(const Score& score, const std::filesystem::path& path) {
    check(canSavePiano(score), "a .piano source is required, use MIDI export for MIDI input");
    check(extension(path) == ".piano", "expected .piano output");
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
    writeExclusive(path, output);
}

void saveMidi(const Score& score, const std::filesystem::path& path) {
    const auto ext = extension(path);
    check(ext == ".mid" || ext == ".midi", "expected .mid or .midi output");
    check(score.duration > 0 && score.duration <= maxSeconds && !score.events.empty(),
          "invalid score duration or events");
    Notation fallback;
    fallback.tempos.push_back({0, 120});
    const auto& x = score.notation ? *score.notation : fallback;
    constexpr int ppq = 7680;
    auto tick = [](double beat) {
        check(beat >= 0 && beat <= maxBeats + 1e-8, "invalid MIDI position");
        return int(std::lround(beat * ppq));
    };
    string track;
    int previous = 0;
    auto delta = [&](double beat) {
        int now = tick(beat);
        appendVlq(track, now - previous);
        previous = now;
    };
    auto meta = [&](double beat, int type, const string& bytes) {
        delta(beat);
        track += '\xff';
        track += char(type);
        appendVlq(track, int(bytes.size()));
        track += bytes;
    };
    if (!score.title.empty()) {
        check(score.title.size() <= 256 && validText(score.title), "invalid score title");
        meta(0, 3, score.title);
    }
    meta(0, 0x58, {char(x.numerator), char(std::countr_zero(unsigned(x.denominator))), 24, 8});
    if (x.tonic >= 0) {
        int fifths = (7 * (x.tonic + (x.minor ? 3 : 0))) % 12;
        if (fifths > 6)
            fifths -= 12;
        meta(0, 0x59, {char(fifths), char(x.minor)});
    }
    // Format 0 preserves simultaneous CC / note ordering across importers.
    size_t tempo = 0, marker = 0;
    auto advance = [&](double beat) {
        for (;;) {
            double t = tempo < x.tempos.size() ? x.tempos[tempo].beat : maxBeats + 1.;
            double m = marker < x.sections.size() ? x.sections[marker].beat : maxBeats + 1.;
            if (std::min(t, m) > beat)
                return;
            if (t <= m)
                meta(t, 0x51, be(int(std::lround(60000000. / x.tempos[tempo++].bpm)), 3));
            else
                meta(m, 6, x.sections[marker++].label);
        }
    };
    for (const auto& e : score.events) {
        check(e.seconds >= 0 && e.seconds <= score.duration && e.b >= 0 && e.b <= 127 &&
                  ((e.type == 2 && pedal(e.a)) ||
                   ((e.type == 0 || (e.type == 1 && e.b)) && e.a >= 21 && e.a <= 108)),
              "invalid MIDI event");
        auto beat = x.beats(e.seconds);
        advance(beat);
        delta(beat);
        track += char(e.type == 0 ? 0x80 : e.type == 1 ? 0x90 : 0xb0);
        track += char(e.a);
        track += char(e.b);
    }
    const auto end = x.beats(score.duration);
    advance(end + 1e-8);
    meta(end, 0x2f, "");
    string file =
        "MThd" + be(6, 4) + be(0, 2) + be(1, 2) + be(ppq, 2) + "MTrk" + be(int(track.size()), 4) + track;
    check(file.size() <= maxBytes, "MIDI file would exceed input limit");
    writeExclusive(path, file);
}

std::vector<double> sectionTimes(const Score& score) {
    vector<double> times;
    if (score.notation) {
        const auto& x = *score.notation;
        times.reserve(x.sections.size());
        for (const auto& marker : x.sections)
            times.push_back(x.seconds(marker.beat));
    }
    return times;
}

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
    for (int cc : {64, 66, 67}) {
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
} // namespace

std::string analyzeScore(const Score& score) {
    check(score.notation && !score.notation->notes.empty(), "analysis needs a loaded score");
    const auto& x = *score.notation;
    const auto barLength = x.barLength();
    const auto count = int(x.notes.size());
    int lowV = 127, highV = 1, diatonic = 0;
    int depressed = 0, peak = 0, sustain = 0, pedalChanges = 0;
    int warningCount = 0;
    double lastPedal = 0, sustained = 0;
    double slow = 1000, fast = 0;
    vector<string> warnings;
    auto warn = [&](const string& s) {
        ++warningCount;
        if (warnings.size() < 64)
            warnings.push_back(s);
    };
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
    for (auto& t : x.tempos) {
        slow = std::min(slow, t.bpm);
        fast = std::max(fast, t.bpm);
    }

    std::map<string, Voice> voices;
    vector<std::map<string_view, SectionVoice>> sections(x.sections.size());
    vector<Bar> bars(size_t(std::ceil(x.writtenLength / barLength - 1e-9)));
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

    std::ostringstream out;
    out.imbue(std::locale::classic());
    out << std::setprecision(8) << "{\"title\":" << quote(score.title) << ",\"seconds\":" << score.duration
        << ",\"notes\":" << count << ",\"meter\":\"" << x.numerator << '/' << x.denominator << "\",\"key\":";
    if (x.tonic < 0)
        out << "null";
    else
        out << quote((x.spelledTonic.empty() ? string(names[x.tonic]) : x.spelledTonic) +
                     (x.minor ? " minor" : " major"));
    out << ",\"tempoQpm\":[" << slow << ',' << fast << "],\"tempoChanges\":" << x.tempos.size() - 1
        << ",\"velocity\":[" << lowV << ',' << highV << "],\"peakKeys\":" << peak
        << ",\"sustainRatio\":" << sustained / score.duration << ",\"sustainEvents\":" << pedalChanges
        << ",\"inScaleRatio\":";
    if (x.tonic >= 0)
        out << double(diatonic) / count;
    else
        out << "null";
    pedalReport(out, score);
    motionReport(out, x);
    out << ",\"voices\":[";
    bool first = true;
    for (const auto& [name, v] : voices) {
        if (!first)
            out << ',';
        first = false;
        const double mean = v.velocity / v.count;
        out << "{\"name\":" << quote(name) << ",\"notes\":" << v.count << ",\"range\":[" << v.low << ','
            << v.high << "],\"meanVelocity\":" << mean << ",\"velocityRange\":[" << v.minVelocity << ','
            << v.maxVelocity << "],\"velocityStdDev\":" << std::sqrt(std::max(0., v.sumSquares / v.count - mean * mean))
            << ",\"meanGate\":";
        if (x.imported)
            out << "null,\"meanOffsetMs\":null";
        else
            out << v.gate / v.count << ",\"meanOffsetMs\":" << v.delayMs / v.count;
        out << '}';
    }
    out << "],\"sections\":[";
    const auto starts = sectionTimes(score);
    for (size_t i = 0; i < x.sections.size(); ++i) {
        const auto& s = x.sections[i];
        if (i)
            out << ',';
        out << "{\"beat\":" << s.beat << ",\"name\":" << quote(s.label) << ",\"seconds\":" << starts[i]
            << ",\"voices\":[";
        first = true;
        for (const auto& [name, part] : sections[i]) {
            if (!first)
                out << ',';
            first = false;
            out << "{\"name\":" << quote(name) << ",\"notes\":" << part.notes
                << ",\"meanVelocity\":" << double(part.velocity) / part.notes << '}';
        }
        out << "]}";
    }
    out << "],\"bars\":[";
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
    out << "],\"warningCount\":" << warningCount << ",\"warnings\":[";
    for (size_t i = 0; i < warnings.size(); ++i) {
        if (i)
            out << ',';
        out << quote(warnings[i]);
    }
    out << "]}";
    return out.str();
}
} // namespace piano
