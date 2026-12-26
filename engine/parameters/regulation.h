#pragma once
#include "parameters/keyboard.h"

namespace piano::physics {
namespace {
// These windows and gains are calibration of the virtual grand. They
// are evaluated only during preparation, never in the callback.
struct Regulation {
    int k;
    explicit Regulation(int key) : k(key) {}
    // Smooth transition between the long unisons and the short treble.
    float middleRegister = ease((k - 55.f) / 6.f) * (1 - ease((k - 70.f) / 8.f));
    // The transition from the lower treble to the last damped wires
    // changes both the unison beat period and the bridge response.
    float slowBeat = ease((k - 70.f) / 4.f) * (1 - ease((k - 76.f) / 5.f));
    float transition = ease((k - 76.f) / 4.f);
    float lowerTreble = ease((k - 72.f) / 2.f) * (1 - transition);
    float upperTreble = transition * (1 - ease((k - 82.f) / 7.f));
    float shoulderKeys = ease((k - 72.f) / 7.f) * (1 - ease((k - 86.f) / 7.f));
    float winding = 1 - ease((k - 38.f) / 9.f);
    float longString = 1 - ease((k - 42.f) / 23.f);
    float shortString = unit((k - 68.f) / 12.f);
    float shortWire = ease((k - 70.f) / 11.f);
    float tip = ease((k - 98.f) / 9.f);
    float panPosition(float t) const {
        // The short treble wires approach the right side of the player.
        // Compensate for energy shared with the central frame and plate.
        float pan = (t - .32f) * .41f + .19f * ease((k - 59.f) / 29.f);
        pan += .023f * ease((k - 68.f) / 20.f) - .074f * (1 - ease((k - 34.f) / 21.f));
        return pan;
    }
    float contactGain() const {
        // Empirical transmission of broadband hammer load across the
        // bridge transition and into the much shorter treble strings.
        float amount = 1 - ease((k - 63.f) / 20.f);
        amount *= 1 - .52f * ease((k - 32.f) / 13.f) * (1 - ease((k - 53.f) / 10.f));
        return amount;
    }
    float detuning() const {
        float spacing = curve(k, {.47f, 1.63f, 1.10f, 1.02f, 1.06f, .29f, .13f, .06f, .05f}) *
                       (1 + .09f * std::sin(1.73f * k));
        spacing *= 1 - .15f * middleRegister;
        spacing *= .68f + .32f * ease((k - 41.f) / 12.f);
        return spacing;
    }
    float trimLevel() const {
        // R32. Log2 pressure at the original octave knots, starting at A0.
        // Each knot combines two linear gains and an empirical dB curve.
        // See research/experiments/trim.py for the derivation.
        float level = std::exp2(curve(k, {-2.760947097f, -2.768730126f, -2.761334610f,
                                         -2.519441535f, -1.577398000f, -0.893227901f,
                                         -1.529575858f, -2.399600317f, -3.185392277f}));
        if (k < 29)
            level *= 1 + .4f * unit((k - 23.f) / 5.f);
        if (k >= 29 && k <= 40)
            level *= 1 - .12f * unit((35.f - k) / 6.f) + .13f * unit((k - 36.f) / 4.f);
        // Regulation of the two bridge regions. Keep the high strings
        // present as the decay shortens. Use one level at every dynamic.
        float voicing = 0;
        if (k == 91 || k == 105)
            voicing -= k == 91 ? 1.35f : 1.1f;
        if (k == 92 || k == 104)
            voicing += 1.1f;
        voicing -= 1.15f * ease((k - 50.f) / 10.f) * (1 - ease((k - 65.f) / 6.f));
        voicing += 3.4f * tip;
        voicing += 1.4f * (1 - ease((k - 21.f) / 6.f));
        level *= std::exp2(voicing / 6.0206f);
        return level;
    }
    // Additional loss through the bridge for motion normal to the board.
    float normal = curve(k, {0.f, .18f, .34f, .63f, 2.35f, 3.26f, .39f, 1.64f, 3.12f});
    float pooled = curve(k, {.024f, .059f, .125f, .132f, .158f, .248f, .17f, .086f, .067f});
    float detune = detuning();
    float trim = trimLevel();
    float offsetCents(int j, int n, float fn, float b, int strings) const {
        float d = (j - .5f * (strings - 1)) * detune * (j == 0 ? 1.09f : .94f);
        // Avoid a perfectly correlated notch sweeping through every overtone.
        // Upper modes share the bridge and exhibit smaller relative splits.
        float locking =
            std::pow(float(n), -.60f * unit((k - 30.f) / 18.f) - .25f * unit((k - 64.f) / 8.f));
        if (n > 1)
            d *= locking * (1 + .24f * std::sin(float(n * j + k + 3 * n)));
        if (strings == 2 && n > 1) {
            // Allow a small difference in bending stiffness across
            // a wound pair. First-order change in cents at fixed F1
            // for a relative B spread of 1.5%, tapered at high modes.
            float x = fn / 1670.f;
            d += .015f * (j - .5f) * 865.62f * b * (n * n - 1.f) /
                 ((1 + b * n * n) * (1 + x * x * x * x));
        }
        return d;
    }
};
} // namespace
} // namespace piano::physics
