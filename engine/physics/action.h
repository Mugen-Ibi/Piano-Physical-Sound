#pragma once
#include "physics/returns.h"
#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>

namespace piano::physics {
// Key position is fixed throughout a performance. Keep the projections
// separate from velocity and accumulated motion to preserve rounding.
struct ImpactDirection {
    dsp::Vec4 x, v;
    void init(int first, int k) {
        for (int i = 0; i < 4; ++i) {
            int j = first + i + 1;
            float at = .087f * j * (k - 74) + 1.31f * j * j;
            simd::set(x, i, std::sin(at));
            simd::set(v, i, std::cos(at));
        }
    }
};
struct KeyProjection {
    dsp::Vec4 action[3], frame[8];
    float kick, kickExponent, flex, flexExponent, tail, tailExponent, actionGain, frameGain;
    void init(int k) {
        for (int i = 0; i < 12; ++i)
            simd::set(action[i / 4], i % 4, std::sin((.1f + .8f * (k - 21.f) / 87.f) * pi * (i + 1)));
        const float at = (.09f + .82f * (k - 21.f) / 87.f) * pi;
        for (int j = 0; j < 32; ++j)
            simd::set(frame[j / 4], j % 4, std::sin(at * (j + 1) + .97f * j * j));
        kick = curve(k, {.0002f, .00028f, .00053f, .00158f, .0021f, .0041f, .0062f, .0115f, .015f});
        kickExponent = .82f - .085f * unit((k - 94.f) / 14.f);
        flex = curve(k, {.00013f, .00027f, .00038f, .00047f, .0006f, .00088f, .00138f, .00261f, .00284f});
        flexExponent = .8f - .30f * unit((k - 93.f) / 10.f);
        tail = curve(k, {.00024f, .00039f, .000255f, .00021f, .00020f, .00041f, .00255f, .00392f, .00408f});
        tailExponent = 1.13f - .35f * unit((k - 78.f) / 15.f);
        const float highWire = ease((k - 85.f) / 16.f);
        actionGain = 1 - .79f * highWire;
        frameGain = 1 - .85f * highWire;
    }
};
// Short treble impact radiated by the action and adjacent board.
// Two rotations in opposition let each band build up over several ms.
struct Impact {
    Frame ring, rise;
    void tune(int i, float f, float weight, float dt) {
        const float loss = 85.f + 145.f * ease((f - 1450.f) / 1900.f);
        const float side = -.47f * std::sin(.014f * f);
        ring.tune(i, f, dt, loss, weight, side);
        // Spread the initial drive of the near-field modes over a longer
        // interval. The late decay, modal frequencies and phases are unchanged.
        rise.tune(i, f, dt, loss * 2.25f, weight, side);
    }
    void excite(const ImpactDirection &direction, float kick) {
        const dsp::Vec4 x = _mm_mul_ps(_mm_set1_ps(kick), direction.x);
        const dsp::Vec4 v = _mm_mul_ps(_mm_set1_ps(kick), direction.v);
        ring.x = _mm_add_ps(ring.x, x);
        rise.x = _mm_add_ps(rise.x, x);
        ring.v = _mm_add_ps(ring.v, v);
        rise.v = _mm_add_ps(rise.v, v);
    }
};

// Mechanism, short rail motion and frame modes are driven by the same
// physical launch speed as the string. No reconstruction from MIDI level.
struct Action {
    std::array<dsp::Pole, 3> actionModes{};
    std::array<float, 12> railWidth{};
    Keybed bed;
    DamperReturn returns;
    std::array<Frame, 8> frame{};
    std::array<Impact, 4> impact{};
    int impactFrames{};
    std::array<float, 88> releaseStrength{};
    float dt;
    float noise{}, knock{}, lp{}, slow{}, noiseScale;
    float pedalImpulse{}, pedalBody{}, felt{}, keybed{}, returnKick{}, returnThump{};
    static constexpr std::uint32_t seed = 12345, multiplier = 1664525, increment = 1013904223;
    std::uint32_t rng = seed;
    KeyProjection projection[88];
    static constexpr int firstImpact = 77;
    ImpactDirection direction[109 - firstImpact][4];
    dsp::Vec4 landingBand[5];

    Action(int rate, float step) : dt(step) {
        for (int k = 21; k <= 108; ++k)
            projection[k - 21].init(k);
        for (int k = firstImpact; k <= 108; ++k)
            for (int group = 0; group < 4; ++group)
                direction[k - firstImpact][group].init(4 * group, k);
        for (int j = 4; j < 24; ++j)
            simd::set(landingBand[j / 4 - 1], j % 4, .62f / (1 + .034f * (j - 7) * (j - 7)));
        bed.init(dt);
        returns.init(dt);
        noiseScale = std::sqrt(rate / 48000.f);
        // Short-lived flexure of the action rail / key bed. The broadband
        // impact drives this second path even for a very short treble string.
        int j = 0;
        for (float f :
             {113.f, 155.f, 197.f, 242.f, 295.f, 374.f, 441.f, 517.f, 629.f, 758.f, 916.f, 1194.f}) {
            // Half the difference of sin(n*pi*x/length) at the two
            // pickup positions used in plate.cu, 19 cm apart.
            railWidth[j] = -std::cos(.5f * pi * (j + 1)) * std::sin((.095f / 1.48f) * pi * (j + 1));
            actionModes[j / 4].tune(j % 4, f, 42 + .027f * f, 1, dt);
            ++j;
        }
        constexpr float frameHz[] = {84,  109, 137,  155,  171,  196,  206,  225,  246,  267, 296,
                                     315, 343, 368,  397,  437,  484,  521,  576,  615,  658, 734,
                                     841, 957, 1327, 1489, 1578, 1678, 1778, 2111, 2457, 3041};
        for (int i = 0; i < 32; ++i)
            frame[i / 4].tune(i % 4, frameHz[i], dt);
        constexpr float attackHz[] = {941, 997, 1181, 1393, 1651, 2183, 2897, 3671};
        constexpr float weights[] = {.83f * 1.10f, .71f * 1.10f, .36f, .30f, .27f, .60f, .48f, .54f};
        for (int i = 0; i < 8; ++i)
            impact[i / 4].tune(i % 4, attackHz[i], weights[i], dt);
        // Slow case response to the upper action. Paired rotations start
        // in opposition so a blow adds no instantaneous pressure step.
        auto caseMode = [&](int i, float f, float loss, float weight) {
            const float side = -.47f * std::sin(.014f * f);
            impact[2].ring.tune(i, f, dt, loss, weight, side);
            impact[2].rise.tune(i, f, dt, 3 * loss, weight, side);
        };
        caseMode(0, 88, 16, 1);
        caseMode(1, 146, 20, .84f);
        caseMode(2, 340, 32, 1.5f);
        caseMode(3, 565, 38, 1.35f);
        // The underside of the upper action also radiates below the
        // first string mode. These slightly longer resonances fill the
        // gaps between the slow case motion and the sharp impact.
        constexpr float actionHz[] = {442, 712, 873, 1510};
        constexpr float actionGain[] = {.64f, .72f, .77f, .92f};
        for (int i = 0; i < 4; ++i) {
            const float f = actionHz[i], loss = .4f * (130.f + .052f * f);
            const float weight = actionGain[i] * std::sqrt(.4f) * (i < 2 ? .65f : 1.f);
            const float side = -.47f * std::sin(.014f * f);
            impact[3].ring.tune(i, f, dt, loss, weight, side);
            impact[3].rise.tune(i, f, dt, 4 * loss, weight, side);
        }
    }
    void reset() {
        for (auto &p : actionModes)
            p.x = p.v = _mm_setzero_ps();
        for (auto &p : frame)
            p.x = p.v = _mm_setzero_ps();
        bed.reset();
        returns.reset();
        impactFrames = 0;
        for (auto &p : impact)
            p.ring.x = p.ring.v = p.rise.x = p.rise.v = _mm_setzero_ps();
        noise = knock = lp = slow = 0;
        pedalImpulse = pedalBody = felt = keybed = 0;
        returnKick = returnThump = 0;
        releaseStrength.fill(0);
        rng = seed;
    }

    // One draw per frame, including silence. Square the affine map modulo
    // 2^32 to skip the prefix without rendering it. next() takes the next draw.
    static std::uint32_t noiseStateAt(std::uint64_t frame) noexcept {
        std::uint32_t state = seed, a = multiplier, b = increment;
        while (frame) {
            if (frame & 1)
                state = a * state + b;
            b *= a + 1;
            a *= a;
            frame >>= 1;
        }
        return state;
    }

    void strike(int k, float speed) {
        bed.cancel(k);
        bed.excite(k, speed);
        returns.arm(k, speed);
        // Estimate the unconstrained return from this key's attack. A
        // guided release later changes only its landing, not this pulse.
        releaseStrength[k - 21] = Keybed::pulseFloor + .00172f * std::sqrt(unit(speed / 4.2f));
        const auto &key = projection[k - 21];
        const float kick = key.kick * std::pow(speed, key.kickExponent);
        if (k >= firstImpact) {
            const auto &atKey = direction[k - firstImpact];
            if (k > 80) {
                const float impulse = .2f * std::pow(speed * .25f, 1.36f) * ease((k - 80.f) / 13.f) *
                                      (1 - .45f * ease((k - 98.f) / 9.f));
                impact[0].excite(atKey[0], impulse);
                impact[1].excite(atKey[1], impulse);
                if (k > 87)
                    impact[2].excite(atKey[2], .0045f * speed * ease((k - 87.f) / 16.f));
            }
            const float drive = std::pow(speed * .25f, 1.18f) * (.085f * ease((k - 76.f) / 18.f));
            impact[3].excite(atKey[3], drive);
            // More than 30 time constants of the slowest mode.
            impactFrames = int(2.f / dt);
        }
        const dsp::Vec4 railGain = _mm_set1_ps(key.actionGain);
        for (int i = 0; i < 3; ++i) {
            const dsp::Vec4 impulse = _mm_mul_ps(_mm_set1_ps(kick), key.action[i]);
            auto &railVelocity = actionModes[i].v;
            railVelocity = _mm_add_ps(railVelocity, _mm_mul_ps(impulse, railGain));
        }
        const float flex = key.flex * std::pow(speed, key.flexExponent);
        const float tail = key.tail * std::pow(speed, key.tailExponent);
        const dsp::Vec4 frameGain = _mm_set1_ps(key.frameGain);
        for (int i = 0; i < 8; ++i) {
            const dsp::Vec4 impulse = _mm_mul_ps(key.frame[i], _mm_set1_ps(i < 6 ? flex : tail));
            auto &xFrame = frame[i].x;
            xFrame = _mm_add_ps(xFrame, _mm_mul_ps(impulse, frameGain));
        }
        noise = std::min(.08f, noise + .0032f * speed * (1.f + 1.25f * unit((speed - 2.f) / 2.5f)));
        knock = std::min(.08f, knock + .0039f * speed);
    }
    void release(int k, float support, float delay = 0) {
        bed.arm(k, delay);
        float pulse = releaseStrength[k - 21] * (1 - .43f * support);
        returnKick = std::min(.012f, returnKick + pulse);
    }
    void stop(int midi) {
        bed.cancel(midi);
        returns.cancel(midi);
        releaseStrength[midi - 21] = 0;
    }
    void landKey(int k) {
        const float back = bed.settle(k, releaseStrength[k - 21]);
        if (back != 0) {
            // Finite contact with the back-rail felt excites low frame
            // modes. Use the same key-position projection as at key-down.
            const auto &key = projection[k - 21];
            for (int i = 1; i < 6; ++i) {
                const dsp::Vec4 x = _mm_mul_ps(_mm_set1_ps(back), key.frame[i]);
                frame[i].x = _mm_add_ps(frame[i].x, _mm_mul_ps(x, landingBand[i - 1]));
            }
        }
    }
    struct Sample {
        float pressure, railSide, caseMid, caseSide;
    };
    Sample next(float mechanical, Keybed::Mask landings, int i) {
        rng = multiplier * rng + increment;
        float white = noiseScale * ((int(rng >> 8) - 8388608) / 8388608.f);
        lp += dt * 10000 * (white - lp);
        slow += dt * 1840 * (white - slow);
        float rail = 0, railSide = 0;
        int lane = 0;
        for (auto &p : actionModes) {
            const dsp::Vec4 a = p.run(0);
            for (int j = 0; j < 4; ++j) {
                const float y = simd::get(a, j);
                rail += y;
                railSide += y * railWidth[lane++];
            }
        }
        // The pedal train reaches the frame more slowly than a hammer.
        pedalImpulse = std::min(.014f, pedalImpulse + mechanical);
        pedalBody += dt * 325 * (pedalImpulse - pedalBody);
        pedalImpulse *= 1 - 43 * dt;
        returnThump += dt * 680 * (returnKick - returnThump);
        returnKick *= 1 - 68 * dt;
        felt += dt * 10000 * (lp - felt);
        keybed += dt * 10000 * (slow - keybed);
        float action =
            .2f * mix(lp, felt, .9f) * noise +
            mix(slow, keybed, .9f) * (knock + pedalBody + returnThump) + rail;
        noise *= 1 - 190 * dt;
        knock *= 1 - 54 * dt;
        for (auto mask = landings; mask; mask &= mask - 1)
            landKey(Keybed::start + std::countr_zero(mask));
        dsp::Vec4 box = bed.next(), boxSide = _mm_mul_ps(box, bed.ring.side);
        const dsp::Vec4 fall = returns.next(i);
        box = _mm_add_ps(box, fall);
        boxSide = _mm_add_ps(boxSide, _mm_mul_ps(fall, returns.ring.side));
        for (auto &p : frame) {
            dsp::Vec4 a = p.next();
            box = _mm_add_ps(box, a);
            boxSide = _mm_add_ps(boxSide, _mm_mul_ps(a, p.side));
        }
        return {action, railSide, dsp::sum4(box), dsp::sum4(boxSide)};
    }

    // Direct near-field impulses bypass both the room and the pickup.
    void addNearField(float &left, float &right) {
        // Near-field path. Sending the impact through the diffuse
        // room produced an excessive 1 kHz tail at 60–120 ms.
        if (impactFrames > 0) {
            --impactFrames;
            dsp::Vec4 strike = _mm_setzero_ps(), offAxis = strike;
            for (auto &p : impact) {
                dsp::Vec4 a = _mm_sub_ps(p.ring.next(), p.rise.next());
                strike = _mm_add_ps(strike, a);
                offAxis = _mm_add_ps(offAxis, _mm_mul_ps(a, p.ring.side));
            }
            left += dsp::sum4(strike) + dsp::sum4(offAxis);
            right += dsp::sum4(strike) - dsp::sum4(offAxis);
        }
    }
};
} // namespace piano::physics
