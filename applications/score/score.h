#pragma once

#include <cstddef>
#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace piano {

struct Event {
    double seconds;
    int type; // 0: release, 1: strike, 2: pedal
    int a;    // MIDI key or CC number
    int b;    // release velocity (0 if omitted), strike velocity or CC value
};

struct SectionMark {
    double seconds;
    std::string label; // UTF-8
};

struct Notation;
struct Score {
    std::vector<Event> events;
    double duration = 0; // seconds, including written rests but excluding acoustic tail
    std::string title;
    std::shared_ptr<Notation> notation; // opaque copy-on-write data, never needed by the audio thread
};

// Control thread only. Invalid data and I/O failures throw std::runtime_error.
Score loadScore(const std::filesystem::path& path);
// Edit a loaded score that is not being read by a player/exporter. The index is
// into events (including pedals and releases), and must identify a strike.
void setNoteVelocity(Score& score, std::size_t eventIndex, int velocity);
bool canSavePiano(const Score& score);
void savePiano(const Score& score, const std::filesystem::path& path);
void saveMidi(const Score& score, const std::filesystem::path& path);
// Explicit starts in score time, preserving source order at ties. No end sentinel.
std::vector<double> sectionTimes(const Score& score);
std::vector<SectionMark> sectionMarks(const Score& score);
std::string analyzeScore(const Score& score); // UTF-8 JSON

} // namespace piano
