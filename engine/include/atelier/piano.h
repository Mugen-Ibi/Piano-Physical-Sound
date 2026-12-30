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
    friend class Host;
    // Prepared playback only, before the first render on the isolated instrument.
    void alignActionNoise(std::uint64_t frame) noexcept;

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
    // Same instant as inspect(). No history required. A dormant course
    // or invalid pitch returns false and clears out.
    bool inspectUnison(int midi, Unison &out) const noexcept;
    // Same thread. Capture launches while enabled (off by default). Disabling
    // discards all traces. A reset clears traces but preserves the setting.
    void observeContacts(bool enable) noexcept;
    // False leaves out unchanged. A pending launch is valid with count == 0.
    bool inspectContact(int midi, HammerTrace &out) const noexcept;
    void reset();
    void setParams(const Params &);
    void noteOn(int midi, int velocity);
    void noteOff(int midi);
    // Optional MIDI note-off velocity. 1..63 guide the key back (1 slowest).
    // 64..127, zero and invalid values sound exactly like noteOff().
    void releaseKey(int midi, int releaseVelocity);
    // Measurement only. Instantly arrest one group of strings under an
    // open pedal, leaving the other strings and the soundboard ringing.
    void stopCourse(int midi);
    void control(int cc, int value);
    void render(float *interleavedStereo, int frames);
};
} // namespace piano
