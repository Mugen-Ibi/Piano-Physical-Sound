#pragma once
#include "include/atelier/mechanism.h"
#include "numerics/curves.h"
#include <cmath>

namespace piano::physics {
constexpr int firstUndamped = firstOpen;

// Estimate the lever's settling time from the launch speed. Values
// above one represent travel at full clearance, not a larger gap.
// The settling interval elapses even when a key stays depressed.
static inline float damperLift(float speed) {
    return 1 + 3.f * (.5f + .5f * unit(speed / 1.7f));
}
static inline void settleDamper(float &remaining, float step, int frames) {
    for (int i = 0; i < frames && remaining > 1; ++i)
        remaining = std::max(1.f, remaining - step);
}

// The string termination and the action both use the same free fall.
// Normalized height is 1 - elapsed^2 until the rail or the strings catch it.
static inline float damperStep(int midi, float dt) {
    return dt / mix(.025f, .013f, (midi - 21) / 87.f);
}
static inline float damperHeight(float &remaining, float step, bool supported) {
    remaining = std::max(supported ? 1.f : 0.f, remaining - step);
    if (remaining > 1)
        return 1;
    return remaining * (2 - remaining);
}

// Shared closed-felt amplitude loss per sample. Wound strings take longer
// to arrest. Grade the change from wedge contact to a flat cushion.
static inline float damperLoss(int k, float dt) {
    float loss = dt * (4.6f + 4.f * ease((k - 24.f) / 10.f) + 21.f * ease((k - 38.f) / 19.f) +
                       21.f * ease((k - 43.f) / 21.f));
    return loss * (1 - .37f * ease((k - 55.f) / 9.f));
}
static inline float seatedPressure(float d) {
    return d * d * (.15f + .85f * d);
}

struct Damper {
    bool held{}, latched{}, alwaysOpen{};
    bool raised() const { return held || latched || alwaysOpen; }
};

static inline float feltFootprint(float t, float fn, int n) {
    // Mean-square mode shape under a finite, Gaussian damper foot.
    // Partial nodes are less affected than antinodes.
    float span = pi * n * mix(.018f, .035f, t);
    float position = mix(.177f, .138f, t);
    float bearing = .5f - .5f * std::exp(-2 * span * span) * std::cos(2 * pi * n * position);
    return .63f + .91f * bearing + .19f * unit(fn / 3500.f);
}

// Fractions of modal velocity lost per sample to the same foot.
// The normal coordinate also drives the motion estimate in the caller.
static inline void updateFoot(float gap, float dampRate, float motion, float excursionScale, float dt,
                              float &pedalLoss, float &slideLoss) {
    float d = 1 - gap;
    // The smoothed modal coordinates are velocity-scaled. Convert
    // to relative excursion at the damper. At part pedal the felt
    // gradually loses contact as the vibration falls below its gap.
    float target = dampRate * d * d, tangential = target;
    if (gap > 0 && gap < 1) {
        float grazing = ease((motion * excursionScale - .5f * gap * gap * gap) * 3.f);
        float seated = seatedPressure(d);
        // A grazing damper arrests normal motion more efficiently
        // than lateral sliding. Both losses converge on full contact.
        target *= mix(seated, 1 + .45f * gap, grazing);
        tangential *= mix(seated, 1 - .68f * gap, grazing);
    }
    pedalLoss += (target - pedalLoss) * (320 * dt);
    slideLoss += (tangential - slideLoss) * (320 * dt);
    if (target == 0 && pedalLoss < 2.e-8f)
        pedalLoss = slideLoss = 0;
}
} // namespace piano::physics
