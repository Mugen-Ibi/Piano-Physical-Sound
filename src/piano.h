#pragma once
#include <memory>

namespace piano {
struct Params {
    float gain = 1, brightness = 1, resonance = 1, room = 1, dynamics = 1, plate = 1;
};

class Piano {
    struct Model;
    std::unique_ptr<Model> m;

  public:
    explicit Piano(int sampleRate);
    ~Piano();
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
