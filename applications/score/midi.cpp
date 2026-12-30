#include "notation.h"
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace piano::notation {
using std::string;
using std::string_view;
using std::vector;

namespace {
bool pedal(int cc) {
    return cc == 64 || cc == 66 || cc == 67;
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
    vector<Tempo> tempos;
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
                    check(len == 3 && tempos.size() < 32768, "invalid or excessive MIDI tempo events");
                    int us = payload.u16() * 256;
                    us += payload.byte();
                    check(us >= 60000, "invalid MIDI tempo");
                    tempos.push_back({beat, 60000000. / us});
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
    x.tempo = TempoMap(std::move(tempos));
    x.writtenLength = finalBeat;
    out.duration = x.tempo.seconds(finalBeat);
    std::stable_sort(raw.begin(), raw.end(), [](auto& a, auto& b) { return a.beat < b.beat; });

    // Merge channels onto one keyboard. Retrigger a depressed key immediately,
    // then release only after all corresponding note-offs have arrived.
    std::array<std::array<int, 128>, 16> held{};
    std::array<int, 128> active{};
    std::array<size_t, 128> last{};
    auto release = [&](int p, double beat, int velocity) {
        auto& note = x.notes[last[p]];
        note.length = beat - note.beat;
        note.off = x.tempo.seconds(beat);
        note.releaseVelocity = velocity;
        out.events.push_back({note.off, 0, p, velocity});
    };
    size_t ccCount = 0;
    for (auto msg : raw) {
        const auto [beat, type, ch, a, b] = msg;
        const double sec = x.tempo.seconds(beat);
        if (type == 2) {
            check(++ccCount <= maxControls, "MIDI pedal limit exceeded");
            out.events.push_back({sec, 2, a, b});
        } else if (type == 1) {
            check(x.notes.size() < maxNotes, "MIDI note limit exceeded");
            if (active[a]++) {
                ++x.retriggers;
                release(a, beat, 0); // synthetic release before restrike
            }
            ++held[ch][a];
            last[a] = x.notes.size();
            x.notes.push_back({beat, 0, a, b, "ch" + std::to_string(ch + 1), 0, 1, 0, sec, 0});
            out.events.push_back({sec, 1, a, b});
        } else if (held[ch][a]) {
            --held[ch][a];
            if (--active[a] == 0)
                release(a, beat, b); // last owner, including note-on with velocity zero
        }
    }
    for (int key = 21; key <= 108; ++key)
        check(!active[key], "MIDI note has no matching release");
}

string encodeMidi(const Score& score) {
    check(score.duration > 0 && score.duration <= maxSeconds && !score.events.empty(),
          "invalid score duration or events");
    Notation fallback;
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
        // The MIDI reader accepts only single-line titles and markers.
        // Keep the marker on a round trip even for a tabbed .piano label.
        if (type == 3 || type == 6) {
            for (auto c : bytes)
                track += c == '\t' || c == '\r' || c == '\n' ? ' ' : c;
        } else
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
    const auto& tempos = x.tempo.changes();
    size_t tempo = 0, marker = 0;
    auto advance = [&](double beat) {
        for (;;) {
            double t = tempo < tempos.size() ? tempos[tempo].beat : maxBeats + 1.;
            double m = marker < x.sections.size() ? x.sections[marker].beat : maxBeats + 1.;
            if (std::min(t, m) > beat)
                return;
            if (t <= m)
                meta(t, 0x51, be(int(std::lround(60000000. / tempos[tempo++].bpm)), 3));
            else
                meta(m, 6, x.sections[marker++].label);
        }
    };
    for (const auto& e : score.events) {
        check(e.seconds >= 0 && e.seconds <= score.duration && e.b >= 0 && e.b <= 127 &&
                  ((e.type == 2 && pedal(e.a)) ||
                   ((e.type == 0 || (e.type == 1 && e.b)) && e.a >= 21 && e.a <= 108)),
              "invalid MIDI event");
        auto beat = x.tempo.beats(e.seconds);
        advance(beat);
        delta(beat);
        track += char(e.type == 0 ? 0x80 : e.type == 1 ? 0x90 : 0xb0);
        track += char(e.a);
        track += char(e.b);
    }
    const auto end = x.tempo.beats(score.duration);
    advance(end + 1e-8);
    meta(end, 0x2f, "");
    string file =
        "MThd" + be(6, 4) + be(0, 2) + be(1, 2) + be(ppq, 2) + "MTrk" + be(int(track.size()), 4) + track;
    check(file.size() <= maxBytes, "MIDI file would exceed input limit");
    // Rounding both tempo and tick positions can put more than 512 events
    // into 10 ms or push the duration beyond a limit. Validate the actual
    // export before opening a file, using the same rules as a later import.
    decode(file, Format::Midi);
    return file;
}
} // namespace piano::notation
