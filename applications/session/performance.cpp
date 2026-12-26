#include "performance.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace piano {

int touchVelocity(int base, float position, bool accent) {
    // Reserve a small edge band for reliably reaching each extreme.
    float t = std::clamp((position - .5f) / .47f, -1.f, 1.f);
    int depth = int(std::lround(t * (t < 0 ? base - 1 : 127 - base)));
    return std::clamp(base + depth + (accent ? 12 : 0), 1, 127);
}

PlaybackStart preparePlayback(const Score& score, double offset) {
    if (!std::isfinite(offset) || offset < 0 || offset > score.duration + 4.)
        throw std::runtime_error("再生位置が範囲外です");
    PlaybackStart command{&score};
    command.offset = offset;
    for (const auto& e : score.events) {
        if (e.seconds >= offset) break;
        ++command.index;
        if (e.a < 0 || e.a > 127) continue;
        if (e.type == 2) {
            if (e.a == 66) {
                if (e.b < 64)
                    command.captured = {};
                else if (command.cc[66] < 64)
                    command.captured = command.keys;
            }
            command.cc[e.a] = static_cast<std::uint8_t>(e.b);
        } else {
            if (e.type == 1) command.attackSoft[e.a] = command.cc[67];
            command.keys[e.a] = static_cast<std::uint8_t>(e.type == 1 ? e.b : 0);
        }
    }
    return command;
}
} // namespace piano
