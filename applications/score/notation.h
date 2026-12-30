#pragma once

#include "score/score.h"
#include <cstdint>
#include <string_view>

namespace piano {
namespace notation {

struct Tempo {
    double beat, bpm, seconds = 0;
};

// A beat is a quarter note. Per-note delays and articulation are applied
// separately from the shared conversion between beats and seconds.
class TempoMap {
  public:
    explicit TempoMap(std::vector<Tempo> raw = {}, double speed = 1.);
    double seconds(double beat) const;
    double beats(double seconds) const;
    const std::vector<Tempo>& changes() const { return points; }

  private:
    std::vector<Tempo> points;
};
} // namespace notation

// Keep written beats and lengths distinct from performed on/off seconds.
struct Notation {
    struct Note {
        double beat, length;
        int pitch, velocity;
        std::string voice;
        double delayMs = 0, gate = 1;
        int line = 0;
        double on = 0, off = 0;
        std::uint32_t eventIndex = 0, velocityOffset = 0;
        int originalVelocity = 0, releaseVelocity = 0;
        bool fixedVelocity = false, scaledVelocity = false;
    };
    struct Marker {
        double beat;
        std::string label;
    };
    std::vector<Note> notes;
    notation::TempoMap tempo;
    std::vector<Marker> sections;
    std::shared_ptr<const std::string> source;
    int numerator = 4, denominator = 4;
    int tonic = -1;
    std::string spelledTonic;
    double writtenLength = 0;
    bool minor = false, imported = false;
    int ignoredKeys = 0, retriggers = 0, changesIgnored = 0;
    double barLength() const { return numerator * 4.0 / denominator; }
};

namespace notation {
constexpr int maxSeconds = 3600, maxBeats = 32768, maxBars = 16384;
constexpr std::size_t maxNotes = 100000, maxControls = 100000, maxBytes = 8 * 1024 * 1024;
constexpr int controllers[] = {64, 66, 67};
constexpr double minSpeed = .25, maxSpeed = 4.;
using Note = Notation::Note;

void check(bool ok, std::string_view message);
std::string lineError(int line, std::string_view msg);
bool validText(std::string_view text);

// Internal codec contract. Only decode() publishes a score after validating
// the shared invariants and attaching the mapping from notes to attacks.
enum class Format { Piano, Midi };
Score decode(std::string data, Format format);
void readText(std::string_view text, Score& out, Notation& notation);
void readMidi(std::string_view bytes, Score& out, Notation& notation);
void requireTextSource(const Score& score);
std::string encodeText(const Score& score);
std::string encodeMidi(const Score& score);

} // namespace notation
} // namespace piano
