#pragma once
#include "parameters/regulation.h"

namespace piano::physics {
namespace {
// Calibration of energy partition for the two polarizations.
// Share beta is dimensionless. Use the same beta in the impulse
// response, hammer displacement, and pressure readout.
struct Partition {
    float beta, uppers, ring, boardMode, woundRing;
};
static inline Partition partition(const Regulation &r, int n, float fn) {
    const int k = r.k;
    const float pooled = r.pooled, winding = r.winding, upperTreble = r.upperTreble;
    float first = n == 1 ? pooled : std::min(pooled, .152f);
    if (n == 1)
        first *= 1 + .2f * ease((k - 44.f) / 8.f) * (1 - ease((k - 57.f) / 10.f));
    float cross = first + (.28f - first) * unit((fn - 950.f) / 1600.f) * unit((n - 1.f) / 6.f);
    // Higher-order bending motion is less efficiently coupled to the bridge.
    float uppers = unit((n - 1.f) / 4.f) * unit((k - 24.f) / 8.f) * unit((76.f - k) / 12.f);
    cross += .083f * uppers * unit((2400.f - fn) / 900.f);
    float ring = unit((k - 56.f) / 15.f) * unit((91.f - k) / 8.f) * unit((3600.f - fn) / 1450.f);
    if (n == 1 || n > 4)
        ring = 0;
    // Less energy enters the slowly decaying second partial here.
    // This projection also enters the moving hammer's compliance.
    if (n == 2)
        ring *= 1 - .82f * upperTreble;
    cross += .162f * ring;
    cross *= 1 - .136f * unit((k - 53.f) / 8.f) * unit((76.f - k) / 6.f);
    // The first low board modes draw energy from the long strings.
    // Higher wound partials project more into the slower polarization.
    // Use the same partition for contact, compliance and radiation.
    const float boardMode = winding * ease((k - 24.f) / 6.f) * ease((fn - 43.f) / 45.f) *
                            (1 - ease((fn - 128.f) / 72.f));
    const float woundRing = winding * ease((fn - 290.f) / 520.f) * ease((n - 3.f) / 4.f) *
                            (1 - ease((fn - 1280.f) / 680.f));
    cross += .11f * woundRing + .04f * winding * ease((fn - 142.f) / 112.f) *
                                  (1 - ease((fn - 375.f) / 215.f));
    // Reduce persistent motion just above the damper break. Use
    // the same fraction for contact compliance and radiation.
    if (n == 1)
        cross *= 1 - .42f * ease((k - 89.f) / 4.f) * (1 - ease((k - 96.f) / 4.f));
    return {cross, uppers, ring, boardMode, woundRing};
}

// Offset from the stiff-string partial (Hz) and the share and spacing
// (Hz) of the second tangential component, present only at F1.
struct LateralPair {
    float split, fraction, separation;
};
static inline LateralPair lateralPair(const Regulation &r, int n, float fn) {
    const int k = r.k;
    const float middleRegister = r.middleRegister, transition = r.transition, slowBeat = r.slowBeat;
    // The less mobile polarization is shared by the strings of this
    // key. Its state is stored per string in strike-axis coordinates.
    float split = (.38f + .0014f * std::min(fn, 1200.f)) * (.86f + .35f * std::cos(.043f * fn));
    // Narrow the separation for the wound partials that radiate
    // in both planes. An overly sharp lateral peak pulls the
    // perceived partial series away from the bending stiffness.
    split *= 1 - .9f * ease((n - 2.f) / 5.f) * (1 - ease((k - firstTrichord) / 9.f)) *
                     (1 - ease((fn - 1360.f) / 620.f));
    float fraction = n == 1 ? curve(k, {0.f, 0.f, 0.f, 0.f, .075f, .318f, .143f, .16f, .14f}) : 0;
    float separation = curve(k, {1.f, 1.f, 1.f, 1.f, 1.84f, 1.89f, 1.15f, 1.31f, 1.4f}) *
                       (1 + .046f * std::sin(k * 1.13f));
    if (n == 1) {
        // A pair of lateral modes accounts for the deeper envelope
        // minimum followed by a recovery in the lower treble.
        fraction *= 1 - .1f * middleRegister;
        float pair = ease((k - 69.f) / 3.f) * (1 - ease((k - 82.f) / 6.f));
        fraction = mix(fraction, mix(.32f, .42f, transition), pair);
        separation = mix(separation, mix(1.55f, 1.04f, transition), pair);
        // Delay the first deep cancellation around the middle of
        // the fifth octave. Adjust both offsets about their mean.
        fraction += .01f * slowBeat;
        separation -= .96f * slowBeat;
        float center = curve(k, {.2f, .26f, .37f, .51f, .75f, .56f, 1.78f, 1.62f, 1.62f});
        center -= .62f * slowBeat;
        split = mix(split, center + fraction * separation, unit((k - 42.f) / 20.f));
        split -= (.43f + .26f * ease((k - 63.f) / 9.f)) * middleRegister;
    }
    return {split, fraction, separation};
}

// Amplitude loss rates in s^-1, not gains per time step. Normal motion
// has both a wire loss and a dissipative projection on the common mode.
// The local transfer correction also appears in the pressure readout.
struct LossRates {
    float wire, bridge, lateral, transfer, relief;
};
static inline LossRates lossRates(const Regulation &r, const Scale &scale, const Partition &projection, int n, float fn) {
    const int k = r.k, strings = scale.strings;
    const float f = scale.f, normal = r.normal, longString = r.longString;
    const float middleRegister = r.middleRegister, upperTreble = r.upperTreble;
    const float shortWire = r.shortWire, shortString = r.shortString;
    const float slowBeat = r.slowBeat, shoulderKeys = r.shoulderKeys;
    const float uppers = projection.uppers, ring = projection.ring;
    const float woundRing = projection.woundRing, boardMode = projection.boardMode;
    // Amplitude loss in s^-1. High partials have shorter lifetimes.
    float waistLoss = unit((k - 35.f) / 6.f) * unit((58.f - k) / 8.f);
    float centerLoss = unit((k - 54.f) / 6.f) * unit((72.f - k) / 7.f);
    float loss =
        .15f + .145f * waistLoss + .083f * centerLoss + .00027f * fn + 1.6e-8f * fn * fn + .0011f * n;
    float bridge = (.4f + .00039f * fn + 9.e-8f * fn * fn) *
                   (.97f + .21f * std::cos(.023f * fn) / (1 + fn / 1500.f));
    bridge *= curve(k, {.45f, .82f, 1.31f, 1.72f, 1.6f, 1.2f, .91f, .58f, .47f});
    bridge += normal / std::pow(float(n), .36f);
    bridge *= 1 - .24f * uppers * unit((2400.f - fn) / 950.f) - .19f * ring;
    // The short treble strings lose energy quickly in common motion.
    float highMode = shortString * unit((n - 1.f) / 1.5f);
    float midrange = unit((k - 53.f) / 8.f) * unit((76.f - k) / 6.f);
    bridge += (.92f * midrange + .32f * shortString) / std::sqrt(float(n));
    // Coupled normal motion and the tangential aftersound have
    // different lifetimes, particularly above the damper break.
    bridge *= 1 - .46f * ease((k - 26.f) / 16.f) * (1 - ease((k - 67.f) / 7.f));
    bridge += 3.5f * shortWire + 2.2f * shortWire * (1 - ease((k - 84.f) / 4.f));
    loss += .52f * shortWire;
    loss -= .1f * ease((k - 23.f) / 6.f) * (1 - ease((k - 43.f) / 6.f));
    if (n == 1) {
        bridge *= 1 - .1f * middleRegister;
        bridge -= .74f * slowBeat + .8f * upperTreble + .28f * shoulderKeys;
    }
    if (n >= 3)
        loss += .49f * middleRegister;
    // A local high-frequency board mode loads less of the long
    // bridge. Reduce the normal load and the frequency-dependent
    // part of the tangential loss together. No change to F1.
    const float ratioHi = fn / 2000.f;
    const float local = ratioHi * ratioHi / (1 + ratioHi * ratioHi);
    const float share = longString * local * ease((fn - 1350.f) / 1600.f);
    const float transfer = 1 - .63f * share;
    bridge *= transfer;
    if (strings == 1) {
        loss += .55f * bridge;
        bridge *= .45f;
    }
    bridge = bridge * (1 - .19f * woundRing) + .125f * boardMode;
    loss *= 1 - .19f * woundRing;
    float slowRate = curve(k, {.23f, .21f, .29f, .402f, .76f, .96f, 1.23f, 1.05f, 1.03f});
    // Use a saturating frequency response for the extra tangential
    // loading of short wires. Lower partials retain a weakly damped
    // component, with the original loading recovered far above fc.
    const float ratio = fn / 3000.f;
    const float relief = shortWire / (1 + ratio * ratio);
    slowRate += .115f * midrange + .43f * highMode * (1 - relief);
    slowRate += .64f * (shortWire - relief) + .47f * ease((k - 68.f) / 10.f) * (1 - ease((k - 80.f) / 6.f));
    if (n >= 3)
        slowRate += .49f * middleRegister;
    if (n == 1) {
        slowRate *= 1 - .4f * middleRegister;
        // The measured late F1 survives longer in the lower
        // treble, but loses energy much faster near the top.
        slowRate += .37f * ease((k - 92.f) / 14.f) -
                    .13f * ease((k - 76.f) / 5.f) * (1 - ease((k - 85.f) / 8.f));
        slowRate += .45f * ease((k - 102.f) / 6.f);
        slowRate -= .16f * slowBeat;
        slowRate -= .25f * ease((k - 72.f) / 5.f) * (1 - ease((k - 78.f) / 4.f));
        slowRate += .45f * upperTreble;
    } else if (n == 2) {
        // Retain the tail after reducing its initial projection.
        slowRate -= .48f * upperTreble;
    }
    const float lateral = (slowRate + .115f * waistLoss + .142f * centerLoss) *
                              (1 - .12f * uppers - .20f * ring) +
                          .00029f * (fn - f) * transfer;
    return {loss, bridge, lateral, transfer, relief};
}
} // namespace
} // namespace piano::physics
