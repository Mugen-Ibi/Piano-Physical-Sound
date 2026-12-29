#pragma once
#include "mechanism.h"
#include <memory>

namespace piano {
struct Params {
    float gain = 1, brightness = 1, resonance = 1, room = 1, dynamics = 1, plate = 1;
};

enum class Backend { Auto, SSE2, AVX2 };
bool available(Backend backend) noexcept;
struct Diagnostics {
    int sampleRate;
    Backend backend;
    unsigned held{}, latched{};
    float sustain{}, rail{}, sostenuto{}, soft{};
};

class Piano {
    struct Model;
    std::unique_ptr<Model> m;

  public:
    explicit Piano(int sampleRate);
    Piano(int sampleRate, Backend backend);
    ~Piano();
    // Control thread only. Rebuilds the simulation, preserving the controls.
    void setSampleRate(int sampleRate);
    Params params() const noexcept;
    Diagnostics diagnostics() const noexcept;
    // Read on the render thread between blocks. No allocations or synchronization.
    void inspect(Mechanism &out) const noexcept;
    void reset();
    void setParams(const Params &);
    void noteOn(int midi, int velocity);
    void noteOff(int midi);
    // Measurement only. Instantly arrest one group of strings under an
    // open pedal, leaving the other strings and the soundboard ringing.
    void stopCourse(int midi);
    void control(int cc, int value);
    void render(float *interleavedStereo, int frames);
};
} // namespace piano
