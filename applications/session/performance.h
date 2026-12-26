#pragma once

#include "score/score.h"
#include <array>
#include <cstdint>

namespace piano {

// Control-thread input policy. Keyboard overrides are temporary. A held
// shortcut must not overwrite the depth selected with the mouse.
struct PedalInput {
    int damperLatch{}, softLatch{};
    bool sostenutoLatch{}, space{}, half{}, softKey{}, sostenutoKey{};

    int damper() const { return space ? 127 : half ? 64 : damperLatch; }
    int sostenuto() const { return sostenutoKey || sostenutoLatch ? 127 : 0; }
    int soft() const { return softKey ? 127 : softLatch; }
};

// Mouse position runs back to front along a key. Keyboard strikes use 0.5.
int touchVelocity(int base, float position, bool accent);

// Plain values passed by the host's transport queue. The control thread owns
// the score. Events exactly at offset are still pending at index.
struct PlaybackStart {
    const Score* score{};
    std::uint64_t index{};
    double offset{};
    std::array<std::uint8_t, 128> keys{}, cc{}, captured{}, attackSoft{};
};

// Reconstruct held notes and pedal edges, never the acoustic tail. Called
// while preparing a command, outside the audio callback.
PlaybackStart preparePlayback(const Score& score, double offset);

} // namespace piano
