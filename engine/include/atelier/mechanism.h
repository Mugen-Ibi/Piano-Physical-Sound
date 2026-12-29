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

struct CourseMotion {
    int wires{};
    bool held{}, latched{}, undamped{};
    float lift{};       // Actual clearance, including the pedal rail. 1 on open courses.
    float vibration{};  // Compressed envelope of transverse modes, not speaker level.
    float speed{};      // Launch speed (m/s), frozen at note-on.
    float attackSoft{}; // Shift at launch, independent of subsequent CC67.
    float firstLoad{1}; // First wire's impulse weight at launch (1 before a stroke).
    float elapsed{-1};  // Seconds since launch. Negative means no launch since reset.
    float released{-1}; // Seconds since note-off, negative while down or untouched.
    float impact{-1};   // Seconds since the first positive force of this blow, if any.
    std::uint32_t strike{};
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
