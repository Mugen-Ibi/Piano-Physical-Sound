#include "notation.h"
#include <algorithm>
#include <array>
#include <iterator>
#include <stdexcept>
#include <utility>

namespace piano {
using std::string;
using std::string_view;
using std::vector;

namespace notation {
void check(bool ok, string_view message) {
    if (!ok)
        throw std::runtime_error(string(message));
}
string lineError(int line, string_view msg) {
    return "line " + std::to_string(line) + ": " + string(msg);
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

TempoMap::TempoMap(vector<Tempo> raw, double speed) {
    check(speed >= minSpeed && speed <= maxSpeed, "tempo multiplier out of range");
    for (const auto& t : raw)
        check(t.beat >= 0 && t.beat <= maxBeats, "tempo position out of range");
    // Preserve input order at equal positions. Last tempo at a beat wins.
    std::stable_sort(raw.begin(), raw.end(), [](auto& a, auto& b) { return a.beat < b.beat; });
    points.reserve(raw.size() + 1);
    points.push_back({0, 120 * speed});
    for (auto t : raw) {
        t.bpm *= speed;
        check(t.bpm >= 60000000. / 0xffffff && t.bpm <= 1000, "tempo out of supported range");
        t.seconds = seconds(t.beat);
        if (t.beat == points.back().beat)
            points.back() = t;
        else
            points.push_back(t);
    }
}

double TempoMap::seconds(double beat) const {
    const auto it = std::upper_bound(points.begin(), points.end(), beat,
                                     [](double b, const Tempo& t) { return b < t.beat; });
    const auto& t = it == points.begin() ? *it : *std::prev(it);
    return t.seconds + (beat - t.beat) * 60 / t.bpm;
}

double TempoMap::beats(double seconds) const {
    const auto it = std::upper_bound(points.begin(), points.end(), seconds,
                                     [](double s, const Tempo& t) { return s < t.seconds; });
    const auto& t = it == points.begin() ? *it : *std::prev(it);
    return t.beat + (seconds - t.seconds) * t.bpm / 60;
}

Score decode(string data, Format format) {
    check(!data.empty() && data.size() <= maxBytes, "missing, empty or oversized score (8 MiB max)");
    Score out;
    auto x = std::make_shared<Notation>();
    if (format == Format::Piano) {
        readText(data, out, *x);
        x->source = std::make_shared<const string>(std::move(data));
    } else
        readMidi(data, out, *x);
    check(!x->notes.empty(), "no piano notes");
    out.duration = std::max(out.duration, out.events.back().seconds);
    const auto beats = x->tempo.beats(out.duration);
    check(out.duration > 0 && out.duration <= maxSeconds && beats <= maxBeats + 1e-8 &&
              x->writtenLength <= maxBeats + 1e-8 &&
              std::max(beats, x->writtenLength) <= maxBars * x->barLength() + 1e-8,
          "invalid or overlong score");
    check(x->tempo.changes().back().seconds <= out.duration + 1e-8, "tempo change after end of score");
    std::stable_sort(x->sections.begin(), x->sections.end(),
                     [](auto& a, auto& b) { return a.beat < b.beat; });
    if (!x->sections.empty())
        check(x->sections.back().beat <= beats + 1e-8, "section after end of score");

    std::array<int, 128> pedals{};
    size_t strike = 0, ccCount = 0;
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
        if (e.type == 2) {
            ++ccCount;
            pedals[e.a] = e.b;
        }
    }
    check(strike == x->notes.size(), "missing attack for note");
    for (int cc : controllers)
        if (pedals[cc]) {
            ++ccCount;
            out.events.push_back({out.duration, 2, cc, 0});
        }
    // The implicit pedal releases also go to the renderer and to the SMF.
    check(ccCount <= maxControls, "controller limit exceeded including pedal releases");
    for (size_t i = 512; i < out.events.size(); ++i)
        check(out.events[i].seconds - out.events[i - 512].seconds >= 0.01,
              "event burst exceeds 512 per 10 ms");
    out.notation = std::move(x);
    return out;
}

} // namespace notation

using notation::check;
using notation::Note;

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

std::vector<double> sectionTimes(const Score& score) {
    vector<double> times;
    if (score.notation) {
        const auto& x = *score.notation;
        times.reserve(x.sections.size());
        for (const auto& marker : x.sections)
            times.push_back(x.tempo.seconds(marker.beat));
    }
    return times;
}

std::vector<SectionMark> sectionMarks(const Score& score) {
    vector<SectionMark> marks;
    if (score.notation) {
        const auto& x = *score.notation;
        marks.reserve(x.sections.size());
        for (const auto& marker : x.sections)
            marks.push_back({x.tempo.seconds(marker.beat), marker.label});
    }
    return marks;
}
} // namespace piano
