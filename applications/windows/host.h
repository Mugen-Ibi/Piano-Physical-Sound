#pragma once
#include "atelier/piano.h"
#include "score/score.h"
#include <array>
#include <memory>
#include <string>
#include <vector>
#include <cstdint>

namespace piano {
struct AudioDevice {
    std::wstring name;
    std::wstring id; // Empty means the default eConsole render device.
};

struct KeyboardState {
    std::array<int, 128> keys{};
    int sustain{}, soft{}, sostenuto{};
    int lastPitch{}, lastVelocity{}; // Last attack across all sources, even after key-up.
    std::uint64_t transport{}; // Independent of the instrument clock.
};

struct HostStats : KeyboardState {
    int rate{}, channels{}, period{}, buffer{};
    double latencyMs{}, queuedMs{}, load{}, averageLoad{}, maxLoad{}, inputMs{}, maxInputMs{};
    std::uint64_t callbacks{}, overruns{}, gaps{}, drops{}, inputs{}, empty{}, nonFinite{}, limited{}, frames{};
    bool lowLatency{}, mmcss{};
    bool currentSignal{}; // Silent diagnostics only. A raw nonzero block in this playback generation.
    float peak{}, left{}, right{};
    Mechanism mechanism;
};

class Host {
  public:
    Host();
    ~Host();
    Host(const Host&) = delete;
    Host& operator=(const Host&) = delete;

    static std::vector<AudioDevice> devices();
    static std::vector<std::wstring> midiInputs();

    // Methods are for one control thread. start() throws on open failure.
    // silentOutput is for benchmarks; the engine still synthesizes and meters.
    void start(const std::wstring& deviceId = {}, bool lowLatency = true, bool silentOutput = false);
    void stop();
    bool running() const;
    std::string error() const;
    HostStats stats() const;
    void observe(bool enabled) noexcept;

    void midiInput(int index); // -1: disconnect
    void params(Params value);
    void note(int pitch, int velocity); // velocity 0 releases
    void cc(int number, int value);
    void panic();

    // Keep the Score immutable and alive until stop() joins the audio thread.
    void play(const Score&, double offsetSeconds = 0);
    // Keep the Score immutable. The host retains this snapshot until the audio
    // thread acknowledges a newer transport command. Released on control thread.
    void playSnapshot(std::shared_ptr<const Score>, double offsetSeconds = 0);
    // Pause preserves the current score. A seek, halt or panic cancels it.
    void pause();
    bool paused() const;
    void resume();
    void halt();
    bool playing() const;
    double position() const;
    // Same parser as WinMM callback. Only call manually if no MIDI input is open.
    void receiveMidi(std::uint32_t message) noexcept;

  private:
    friend struct HostTest; // Device-independent, synchronous callback tests.
    struct State;
    std::unique_ptr<State> state;
};
} // namespace piano
