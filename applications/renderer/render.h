#pragma once
#include "atelier/piano.h"
#include <filesystem>
#include <string>
namespace piano {
struct Score;
void renderWav(const Score &, const std::filesystem::path &, Params params = {});
std::string reportAudio(const Score &, Params params = {});
void renderTone(int midi, int velocity, double seconds, const std::filesystem::path &, Params params = {});
} // namespace piano
