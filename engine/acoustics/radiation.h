#pragma once
#include <cstddef>
#include <memory>

namespace piano {
// Two bridge inputs, two microphone outputs. Each IR frame contains
// [bassL, bassR, trebleL, trebleR]. The caller can release ir after construction.
class Radiation {
    struct State;
    std::unique_ptr<State> state;

  public:
    Radiation(int sampleRate, const float *ir, std::size_t frames, int irRate);
    ~Radiation();
    void reset() noexcept;
    void tick(float bass, float treble, float &outL, float &outR) noexcept;
};
} // namespace piano
