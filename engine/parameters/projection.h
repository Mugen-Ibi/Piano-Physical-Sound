#pragma once
#include "parameters/regulation.h"

namespace piano::physics {
namespace {
// Smooth residual board mobility on a 1/6 octave grid starting at C1.
// The same curve applies to every partial of every string.
static inline float mobility(float hz) {
    constexpr float gain[] = {-2.2f, -.6f, -1.9f, -1.8f, -1.3f, -1.9f, -3.6f, -.7f, -.3f,  .9f, 2.7f,
                              3.f,   -.8f, .3f,   1.3f,  2.3f,  -2.8f, -2.2f, .7f,  2.3f,  1.f, 2.6f,
                              .2f,   .1f,  -1.f,  .3f,   -.4f,  -3.1f, -.7f,  2.9f, -2.2f, .7f, 3.25f,
                              -1.f,  .3f,  .9f,   .7f,   .4f,   .8f,   1.f,   0.f};
    float slot = std::clamp(6 * std::log2(hz / 32.703f), 0.f, 40.f);
    int i = std::min(39, int(slot));
    return std::pow(10.f, .05f * mix(gain[i], gain[i + 1], slot - i));
}

// Readout of a unit transverse velocity. No path from these gains
// to the physical state. Transfer is the bridge loading fraction.
struct Projection {
    float pickup, bridgeRatio, side;
};
static inline Projection projectPressure(const Scale &scale, const Regulation &r, int n, float fn,
                                          float cross, float transfer) {
    const int k = r.k;
    const float f = scale.f, b = scale.b, length = scale.length, tension = scale.tension;
    const float trim = r.trim, shortString = r.shortString;
    const float lowerTreble = r.lowerTreble, upperTreble = r.upperTreble;
    // Transverse bridge force T*dq/dx; regularized high-frequency radiation.
    float impedance = tension / (2 * f * length);
    float radiation = fn / std::sqrt(fn * fn + 175.f * 175.f);
    radiation *= mix(.42f, 1.f, unit((fn - 68.f) / 50.f));
    // Smooth residual mobility above the sparsely resolved board modes.
    radiation *= 1 + (.19f * std::sin(.0137f * fn) + .15f * std::sin(.037f * fn)) /
                         (1 + std::pow(fn / 730.f, 3.f));
    float waist = curve(k, {0.f, .14f, .53f, 1.51f, .38f, 0.f, 0.f, 0.f, 0.f});
    radiation *= 1 + waist * unit((fn - 275.f) / 645.f);
    radiation *= mobility(fn);
    radiation *= 1.f - .14f * unit((n - 1.f) / 4.f) * unit((fn - 1550.f) / 600.f) *
                           unit((k - 30.f) / 8.f) * unit((66.f - k) / 9.f);
    // Weak local mobility at the main bridge is less uniform than the
    // smooth broad-band residual below the plate coincidence region.
    radiation *=
        1.f + .055f * unit((k - 39.f) / 7.f) * unit((70.f - k) / 12.f) * std::cos(fn * .0153f);
    float roll = 1.f / std::sqrt(1 + std::pow(fn / 3200.f, 2.f));
    roll *= std::pow(float(n), -.76f * unit((k - 66.f) / 13.f));
    if (n == 1) {
        roll *= 1 + .11f * upperTreble;
    } else if (n == 2) {
        roll *= 1 + .70f * std::exp(-.5f * std::pow((k - 68.f) / 3.1f, 2.f));
        roll *= std::exp2((6.f * lowerTreble - 4.f * upperTreble) / 6.0206f);
    }
    if (fn > 1700 && n > 1)
        roll *= 1 - .37f * unit((fn - 1700.f) / 800.f);
    float pickup = trim * .041f * impedance * roll * radiation * ((n & 1) ? 1.f : -1.f) /
                        std::sqrt(1 + b * n * n);
    pickup *= 1.f - .12f * shortString - .72f * unit((k - 79.f) / 12.f) *
                                     unit((fn - 4900.f) / 1500.f);
    // Bridge directivity in the upper register. The old, monotone
    // rolloff missed the shoulder below 6 kHz in both recordings.
    const float upper = ease((fn - 2370.f) / 2020.f) * (1 - ease((fn - 5320.f) / 1320.f));
    const float shoulder = (.46f + 1.08f * shortString) * upper * unit(n - 1.f);
    const float stop = .56f * ease((fn - 5560.f) / 1450.f) * (1 - shortString);
    pickup *= 1 + shoulder - stop;
    // Empirical bridge transmission. Keep upper partials in the
    // attack while their energy decays faster than the fundamental.
    float presence = ease((fn - 1800.f) / 400.f) * (1 - ease((fn - 2700.f) / 720.f));
    pickup *= 1 + .32f * presence * ease((n - 3.f) / 2.f) *
                                   ease((k - 39.f) / 8.f) * (1 - ease((k - 72.f) / 8.f));
    float second = ease((k - 40.f) / 8.f) * (1 - ease((k - 56.f) / 6.f));
    float lower = ease((k - 48.f) / 8.f) * (1 - ease((k - 64.f) / 7.f));
    if (n == 2)
        pickup *= 1 - .12f * second;
    if (n == 3 || n == 4)
        pickup *= 1 - .22f * lower;
    if (k < 50) {
        // Broad residual mobility of the bass bridge, in octaves.
        auto bell = [fn](float freq, float spread) {
            float d = std::log2(fn / freq) / spread;
            return std::exp(-.5f * d * d);
        };
        float wound = 1 - ease((k - 41.f) / 9.f);
        float color = 3.8f * bell(102.f, .266f) - 2.4f * bell(320.f, .59f);
        pickup *= std::exp2(wound * color / 6.0206f);
    }
    // Mix transferred and residual power before converting back
    // to pressure. The power fraction is an empirical estimate.
    pickup *= std::sqrt(1 + .77f * (transfer - 1));
    // The distributed plate replaces part of the local pickup. Undo
    // its smooth coloration and part of the upper-frequency rolloff
    // for this branch only. Both paths see the same moving felt.
    float bridgeRatio = (.62f + 2.50f * ease((fn - 480) / 1640)) *
                             (1 - .48f * shortString) * (1 + 1.06f * upper * unit(n - 1.f)) /
                             std::max(.85f, radiation);
    if (n == 1)
        bridgeRatio *= 1 - .30f * ease((fn - 1950.f) / 1150.f);
    float side = pickup * (.42f + .16f * ease((k - 38.f) / 20.f) + .31f * ease((k - 62.f) / 21.f) +
                  .11f * std::cos(.011f * fn)) *
        std::cos(.49f * (n - 1)) * (1 - cross);
    side *= 1 + .16f * ease((k - 76.f) / 5.f) * (1 - ease((k - 91.f) / 6.f));
    side *= 1 - .09f * (1 - ease((k - 38.f) / 9.f));
    // Retain a common fundamental on the short wires while allowing
    // higher bass and midrange partials to radiate further off-axis.
    if (n == 1)
        side *= 1 - .35f * ease((k - 74.f) / 13.f) * (1 - ease((k - 95.f) / 11.f));
    side *= 1 + .21f * ease((fn - 330.f) / 300.f) * (1 - ease((fn - 1390.f) / 650.f)) *
                               (1 - ease((k - 67.f) / 14.f));
    return {pickup, bridgeRatio, side};
}

struct Transient {
    float stretchGain{}, ac{}, as{}, attackPickup{};
};
static inline Transient trebleResponse(const Regulation &r, float fn, float dt, int strings, float pickup) {
    if (r.shortString == 0)
        return {};
    const int k = r.k;
    const float shortString = r.shortString, tip = r.tip, shoulderKeys = r.shoulderKeys;
    float stretchGain, ac, as, attackPickup;
    // Second-order extension of the fundamental in common motion.
    stretchGain = 4.1f * pickup * pickup * ease((k - 91.f) / 4.f) *
                  (1 - .82f * ease((k - 98.f) / 5.f));
    float angle = 2 * pi * (fn + 3.5f) * dt;
    float decay = std::exp(-dt * (44.f + 28.f * tip));
    ac = decay * std::cos(angle);
    as = decay * std::sin(angle);
    attackPickup = pickup * strings * shortString * (.35f + .94f * ease((k - 84.f) / 16.f));
    attackPickup *= 1 - .40f * shoulderKeys;
    float shoulderLoss = ease((k - 76.f) / 4.f) * (1 - ease((k - 86.f) / 8.f));
    attackPickup *= 1 - .29f * ease((k - 82.f) / 8.f) * (1 - ease((k - 94.f) / 6.f));
    attackPickup *= (1 - .8f * shoulderLoss) * (1 + 1.61f * tip);
    return {stretchGain, ac, as, attackPickup};
}

// First four bridge-force components in the normal direction. For each
// component a local resonator and a prompt path share the readout. The
// lateral aftersound and the separate, broadband impact remain independent.
struct LocalMode {
    float c, s, drive, fraction;
};
static inline LocalMode localMode(const Regulation &r, int n, float fn, float loss, float dt) {
    const float tip = 1 - .8f * r.tip;
    // Allow more prompt radiation between the middle and short-wire
    // bands. Their local shares overlap without changing the bandwidth.
    const float middle = ease((r.k - 55.f) / 6.f) * (1 - ease((r.k - 65.f) / 11.f));
    const float upper = ease((r.k - 73.f) / 5.f) * tip;
    const float fraction = .22f * middle + (n == 1 ? .465f : .60f) * upper;
    // Effective bandwidth of an unresolved group of board modes. Bound
    // the buildup time outside the midrange where modal density changes.
    const float eta = mix(.026f, .012f, ease((r.k - 71.f) / 7.f) * tip);
    const float rate = pi * eta * std::clamp(fn, 550.f, 1350.f);
    const float q = std::exp(-dt * (rate + loss));
    const float phase = 2 * pi * fn * dt;
    return {q * std::cos(phase), q * std::sin(phase), -std::expm1(-dt * rate), fraction};
}
} // namespace
} // namespace piano::physics
