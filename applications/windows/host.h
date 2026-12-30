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

struct ContactReadout {
    // The detail view can dwell on a strike while the next one arrives.
    HammerTrace focus, recent;
    bool focusRestored{}, recentRestored{};
    void clear() noexcept {
        focus.midi = recent.midi = 0;
        focusRestored = recentRestored = false;
    }
    bool restored(int midi) const noexcept {
        return focus.midi == midi ? focusRestored : recent.midi == midi && recentRestored;
    }
    const HammerTrace* find(int midi, const Mechanism& motion) const noexcept {
        if (midi < 21 || midi > 108) return nullptr;
        const auto& c = motion.courses[midi - 21];
        const auto& t = focus.midi == midi ? focus : recent;
        return t.midi == midi && t.strike == c.strike && c.elapsed >= 0 ? &t : nullptr;
    }
};

struct UnisonReadout {
    Unison focus, recent;
    int watched{}; // Zero if this packet lacks a sample, even of a silent course.
};

struct HostStats : KeyboardState {
    int rate{}, channels{}, period{}, buffer{};
    double latencyMs{}, queuedMs{}, load{}, averageLoad{}, maxLoad{}, inputMs{}, maxInputMs{};
    double midiOffsetMs{}; // Mean scheduled offset while enabled. Excluded from inputMs (queue only).
    std::uint64_t callbacks{}, overruns{}, gaps{}, drops{}, inputs{}, empty{}, nonFinite{}, limited{}, frames{};
    bool lowLatency{}, mmcss{};
    bool pendingTransport{}; // The observation still belongs to an earlier command.
    bool currentSignal{}; // Silent diagnostics only. A raw nonzero block in this playback generation.
    float peak{}, left{}, right{};
    Mechanism mechanism;
    ContactReadout contacts;
    UnisonReadout unisons;
    const HammerTrace* contact(int midi) const & noexcept { return contacts.find(midi, mechanism); }
    const HammerTrace* contact(int) const && = delete;
    bool measured(int midi) const noexcept {
        return !pendingTransport && unisons.watched && midi >= 21 && midi <= 108 &&
               (unisons.watched == midi || lastPitch == midi);
    }
    const Unison* unison(int midi) const & noexcept {
        if (!measured(midi)) return nullptr;
        const auto& c = mechanism.courses[midi - 21];
        const auto& u = unisons.focus.midi == midi ? unisons.focus : unisons.recent;
        return u.midi == midi && u.strike == c.strike && c.elapsed >= 0 ? &u : nullptr;
    }
    const Unison* unison(int) const && = delete;
};

enum class Pickup { Idle, Preparing, Started, Cancelled, Interrupted };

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
    void watchContact(int midi) noexcept; // 0 skips trace transfer. Requires observe(true).
    void watchUnison(int midi) noexcept; // 0 skips modal transfer. Requires observe(true).

    void midiInput(int index); // -1: disconnect
    // Off by default. Reproduce QPC receipt spacing within the current
    // callback. Even an isolated note may be delayed by up to frames - 1.
    void preserveMidiTiming(bool enabled) noexcept;
    // Live 0x8n only, off by default. Some devices send a constant low
    // value even when they have no release sensor. SMF carries its own data.
    void useMidiRelease(bool enabled) noexcept;
    void params(Params value);
    void note(int pitch, int velocity, int releaseVelocity = 0); // velocity 0 releases
    void cc(int number, int value);
    void panic();

    // Keep the Score immutable and alive until stop() joins the audio thread.
    void play(const Score&, double offsetSeconds = 0);
    // Keep the Score immutable. The host retains this snapshot until the audio
    // thread acknowledges a newer transport command. Released on control thread.
    void playSnapshot(std::shared_ptr<const Score>, double offsetSeconds = 0);
    // Audition an entrance with up to four seconds of simulated history.
    // settings are the current controls. Poll from the control thread to
    // deliver a finished instrument. A newer transport supersedes the task.
    void startPickup(std::shared_ptr<const Score>, double offsetSeconds, Params settings);
    Pickup pollPickup();
    bool preparing() const noexcept;
    // Persists for this take even between delivery of Begin and the next poll.
    bool pickupInterrupted() const noexcept;
    void cancelPickup() noexcept;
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
