#pragma once
#include "numerics/curves.h"
#include <cmath>

namespace piano::physics {
namespace {
// Effective parameters of one collision, held fixed throughout a blow.
// Mass in kg, hardness in N at 1 mm, power dimensionless, hysteresis
// in s/m. These graded values describe the virtual instrument.
struct HammerDesign {
    float mass, hardness, power, hysteresis, periodRatio, treble;
    float stiffness(float velocity, float vh, float brightness, float pressure, float soft, int midi) const {
        float u = velocity / 127.f;
        float compaction = 1 + (.19f + .55f * (1 - treble)) * std::max(0.f, (u - .6f) * 2.5f);
        float middle = ease((midi - 31.f) / 9) * ease((63.f - midi) / 9);
        compaction *= 1 + .42f * middle * ease((u - .27f) / .35f);
        // At low impact speeds the felt's softer outer layer carries more
        // of the load. Freeze the effective stiffness during each collision.
        // Taper across the heavy wound strings and the short treble felt.
        const float surface = ease((midi - 26.f) / 16.f) * (1 - ease((midi - 65.f) / 19.f));
        // A shifted hammer and a shallow strike both load softer felt.
        // Reduce the extra surface correction where the una corda shift
        // already accounts for part of the same drop in stiffness.
        const float shiftLoss = mix(.34f, .54f, pressure) * soft;
        compaction *= 1 - .28f * surface * (1 - ease((vh - .75f) / 2.75f)) * (1 - shiftLoss);
        // Low-register hammers stay compliant on a shallow blow.
        // Use the launch speed after the una corda shift, as above.
        const float lowFelt = 1 - ease((midi - 39.f) / 16.f);
        compaction *= 1 - .50f * lowFelt * (1 - ease((vh - .75f) / 2.75f)) / (1 + 2.25f * vh * vh);
        const float felt = (1 - shiftLoss) * compaction;
        return hardness * std::pow(brightness, mix(3.f, .45f, treble)) * felt;
    }
};

static inline HammerDesign hammerDesign(int k, float t, float f) {
    float treble = unit((k - 62.f) / 10.f);
    float hysteresis = mix(.12f, .03f, treble);
    float mass = mix(.012f, .0037f, t) * (1 - .6f * treble);
    float bassK = curve(k, {57.f, 94.f, 172.f, 276.f, 490.f, 800.f, 1600.f, 3500.f, 5000.f});
    float hardness = std::exp(mix(std::log(bassK), std::log(130.f * std::pow(f / 1000.f, 1.35f)), treble));
    hardness *= curve(k, {1.44f, 1.68f, 1.76f, 1.46f, 1.08f, 1.f, 1.f, 1.f, 1.f});
    float power = mix(mix(2.35f, 3.05f, t), 1.24f, treble);
    // Rigid-target travel scale from the power-law spring's potential
    // at 1 m/s. Express the approximate contact time in string cycles.
    float periodRatio = .0026f * f * std::pow(500 * (1 + power) * mass / hardness, 1 / (1 + power));
    return {mass, hardness, power, hysteresis, periodRatio, treble};
}
} // namespace
} // namespace piano::physics
