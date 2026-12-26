#pragma once
#include "numerics/curves.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <iterator>

namespace piano::physics {
namespace {
// Fit hammer speed per key. Piecewise cubic interpolation in log speed
// gives the lightest touches useful resolution. Precompute once.
static inline std::array<float, 128> hammerSpeeds(int key) {
    const float touch = curve(key, {1.98f, 2.01f, 2.11f, 2.14f, 2.35f, 2.43f, 2.68f, 2.57f, 2.49f});
    const float upper = ease((key - 66.f) / 17.f);
    constexpr int anchors[] = {1, 32, 62, 76, 106, 116, 127};
    constexpr int count = int(std::size(anchors));
    const float offsetDb[count] = {-3.4f, .95f - 1.5f * upper, -2.2f, -1.7f - .65f * upper,
                                   .3f + 1.2f * upper, .25f + 1.6f * upper, 1.65f + .9f * upper};
    float logSpeed[count], slope[count];
    for (int i = 0; i < count; ++i)
        logSpeed[i] = std::log2(.085f + 5.7f * std::pow(anchors[i] / 127.f, touch)) + offsetDb[i] / 6.0206f;
    auto secant = [&](int i) { return (logSpeed[i + 1] - logSpeed[i]) / (anchors[i + 1] - anchors[i]); };
    slope[0] = .86f * secant(0);
    slope[count - 1] = secant(count - 2);
    for (int i = 1; i < count - 1; ++i) {
        const float a = secant(i - 1), b = secant(i);
        slope[i] = a * b > 0 ? 2 * a * b / (a + b) : 0;
    }
    std::array<float, 128> table{};
    for (int i = 0; i < count - 1; ++i) {
        const float span = float(anchors[i + 1] - anchors[i]);
        for (int v = anchors[i]; v <= anchors[i + 1]; ++v) {
            const float x = (v - anchors[i]) / span;
            const float bend = (1 - x) * slope[i] - x * slope[i + 1];
            table[v] = std::exp2(mix(logSpeed[i], logSpeed[i + 1], ease(x)) + span * x * (1 - x) * bend);
        }
    }
    return table;
}

// Empirical transmission controls are ratios, not contact energy.
// R20 diverts part of the darkening to the projection at long
// contact times. Return the revised brightness to the spring law.
struct Voicing {
    float brightness, tint;
};
static inline Voicing voicing(int midi, float velocity, float brightness, float soft, float vh,
                              float power, float periodRatio) {
    // Approximate velocity-dependent upper-partial transmission without
    // changing the hammer's effective mass. Smooth changes on restrikes.
    float pp = curve(midi, {-.05f, .09f, -.33f, -1.14f, -1.68f, -.57f, .35f, 0.f, 0.f});
    float mf = curve(midi, {-1.19f, -1.3f, -1.5f, -1.52f, -.96f, -.4f, -.24f, 0.f, 0.f});
    float ff = curve(midi, {1.25f, .46f, -.77f, -.65f, .66f, 1.17f, .93f, .6f, .45f});
    // Shape-preserving interpolation in log gain. Preserve the measured
    // pp / mf / ff anchors even for keys with a local minimum at mf.
    float a = (mf - pp) / 44, b = (ff - mf) / 40;
    float slope = a * b > 0 ? 2 * a * b / (a + b) : 0;
    float t = velocity < 76 ? unit((velocity - 32.f) / 44.f) : unit((velocity - 76.f) / 40.f);
    float exponent = velocity < 76 ? mix(pp, mf, ease(t)) - 44 * slope * t * t * (1 - t)
                                   : mix(mf, ff, ease(t)) + 40 * slope * t * (1 - t) * (1 - t);
    exponent += .18f * ease((velocity - 116.f) / 11.f) - .43f * ease((32.f - velocity) / 31.f);
    exponent += curve(midi, {.03f, .68f, 1.04f, .84f, .77f, .85f, .44f, .3f, .2f}) *
                (.84f + .16f * ease((velocity - 66.f) / 34.f));
    // Increase transmission at intermediate touch without changing
    // either end of the dynamic range or recolouring held notes.
    exponent += .29f * ease((midi - 54.f) / 10.f) * (1 - ease((midi - 71.f) / 8.f)) *
                ease((velocity - 25.f) / 38.f) * (1 - ease((velocity - 76.f) / 28.f));
    exponent += 4.f / 6.0206f * (1 - ease((midi - 33.f) / 10.f)) *
                ease((velocity - 32.f) / 35.f) * (1 - ease((velocity - 76.f) / 23.f));
    // Moderate the rise in high partials on a hard blow in the last
    // damped treble courses. Leave soft transmission and F1 alone.
    exponent -= .65f * ease((midi - 71.f) / 7.f) * (1 - ease((midi - 88.f) / 5.f)) *
                ease((velocity - 89.f) / 31.f);
    // Excessive softness can extend contact beyond the fundamental's
    // period. Move part of the darkening to the existing upper-partial
    // transmission instead of further reducing the contact stiffness.
    if (brightness < 1) {
        const float cycles = periodRatio * std::pow(std::max(.01f, vh), (1 - power) / (1 + power));
        const float weight = ease((cycles - 0.2f) / 0.45f);
        const float cut = 1 - brightness;
        const float transfer = weight * (cut - cut / (1 + 40.0f * cut));
        brightness += transfer;
        exponent -= 2.0f * transfer;
    }
    const float next = std::exp2(exponent - .65f * soft) - 1;
    return {brightness, next};
}

static inline float launchPressure(float velocity) {
    return ease((velocity - 1.f) / 36.f);
}
static inline float launchSpeed(const std::array<float, 128> &speeds, float velocity, float soft, float pressure) {
    // At very low compression, keep some launch speed and reduce the
    // felt contrast between the worn groove and the adjacent surface.
    const int slot = int(velocity);
    float speed = mix(speeds[slot], speeds[std::min(slot + 1, 127)], velocity - slot);
    return speed * (1 - mix(.12f, .24f, pressure) * soft);
}
} // namespace
} // namespace piano::physics
