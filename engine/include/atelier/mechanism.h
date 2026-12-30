#pragma once
#include <array>
#include <cstdint>

namespace piano {
// The scale belongs to this instrument. Expose the same geometry even when
// the inspector opens before the first audio packet or without a device.
inline constexpr int firstDouble = 29, firstTriple = 41, firstOpen = 89;
constexpr int wireCount(int midi) noexcept {
    return midi < firstDouble ? 1 : midi < firstTriple ? 2 : 3;
}

// The latest completed interval survives a restrike between two paints.
// Both positions use the same sample counter as Mechanism::frame.
struct DamperLanding {
    std::uint64_t off{}, closed{};
};

struct CourseMotion {
    int wires{};
    bool held{}, latched{}, undamped{};
    std::uint8_t observedModes{}; // Up to four, even on a silent course. Zero before the first snapshot.
    float lift{};       // Actual clearance, including the pedal rail. 1 on open courses.
    float vibration{};  // Compressed envelope of transverse modes, not speaker level.
    float speed{};      // Launch speed (m/s), frozen at note-on.
    float attackSoft{}; // Shift at launch, independent of subsequent CC67.
    float firstLoad{1}; // First wire's impulse weight at launch (1 before a stroke).
    float elapsed{-1};  // Seconds since launch. Negative means no launch since reset.
    float released{-1}; // Seconds since note-off, negative while down or untouched.
    float impact{-1};   // Seconds since the first positive force of this blow, if any.
    std::uint32_t strike{};
    float sympathetic{}; // Compressed passive mode amplitude [0,1], including own-course drive.
    int releaseVelocity{}; // Last key-up of this stroke, 1..127. Zero if absent or invalid.
    float returnDelay{}; // Extra travel time due to finger support, in seconds. Independent of the pedals.
    float seatDelay{-1}; // Release to first zero clearance (s). Negative until then, or if undamped.
    DamperLanding landing{};
    float repetitionGap{}; // Seconds key-up immediately before this strike. Zero on first/overlapping note-on.
};

// Instantaneous normal polarization of the main wires, before radiation.
// Quadratures [omega*q, q'] in m/s. Index by mode (fundamental first),
// then wire (the first is unloaded at full shift on multi-wire courses).
// Only [0,modes) x [0,wires) is measured. Unused cells are zero.
struct Unison {
    int midi{}, wires{}, modes{};
    std::uint32_t strike{};
    float x[4][3]{}, v[4][3]{};
};

// One observed launch. The sample window starts at first positive force,
// preserving gaps and recontacts. Statistics cover the entire blow so far.
struct HammerTrace {
    int midi{}, rate{}, count{}; // Only force[0..count) is valid.
    std::uint32_t strike{};     // Same sequence as CourseMotion::strike.
    float delay{-1};            // Seconds from launch to first load, or -1.
    float peak{}, impulse{};    // N and N s.
    float duration{};           // Sum of positive-force intervals, in seconds.
    bool complete{};            // Hammer retired, even if it never made contact.
    bool truncated{};           // Positive force beyond the 8 ms window.
    std::array<float, 768> force{}; // N at the original sample rate, up to 96 kHz.
};

struct Mechanism {
    std::array<CourseMotion, 88> courses{}; // Indexed by MIDI pitch minus 21.
    float soft{}, sustain{}, rail{}, sostenuto{};
    std::uint64_t frame{};
    std::uint32_t generation{};

    constexpr Mechanism() noexcept {
        for (int midi = 21; midi <= 108; ++midi) {
            auto &course = courses[midi - 21];
            course.wires = wireCount(midi);
            course.undamped = midi >= firstOpen;
            course.lift = course.undamped ? 1.f : 0.f;
        }
    }
};
} // namespace piano
