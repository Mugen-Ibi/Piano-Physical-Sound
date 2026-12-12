#pragma once

#include <filesystem>
#include <memory>
#include <string>
#include <vector>

namespace piano {

struct Event {
    double seconds;
    int type; // 0: release, 1: strike, 2: pedal
    int a;    // MIDI key or CC number
    int b;    // velocity or CC value
};

struct Notation;
struct Score {
    std::vector<Event> events;
    double duration = 0; // seconds, including written rests but excluding acoustic tail
    std::string title;
    std::shared_ptr<const Notation> notation; // optional, never needed by the audio thread
};

// Control thread only. Invalid data and I/O failures throw std::runtime_error.
Score loadScore(const std::filesystem::path& path);
void saveMidi(const Score& score, const std::filesystem::path& path);
std::vector<double> sectionTimes(const Score& score); // ordered marker starts in seconds, no end sentinel
std::string analyzeScore(const Score& score); // UTF-8 JSON

} // namespace piano
