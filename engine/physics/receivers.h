#pragma once
#include "dsp/modal.h"
#include "dsp/filters.h"
#include "physics/passive.h"
#include "parameters/keyboard.h"
#include <algorithm>
#include <array>
#include <cmath>

namespace piano::physics {
// The unresolved load projects onto low body modes even for strings
// with no partial in that band. Remove DC and roll off above the body
// resonance band. All struck strings drive this shared linear filter.
struct BridgeLoad {
    float highpass, lowpass;
    float bass{}, first{}, second{};
    explicit BridgeLoad(int rate)
        : highpass(dsp::coefficient(rate, 85.f)), lowpass(dsp::coefficient(rate, 1500.f)) {}
    void reset() { bass = first = second = 0; }
    float next(float x) {
        float y = x - dsp::lowpass(x, highpass, bass);
        return dsp::lowpass(dsp::lowpass(y, lowpass, first), lowpass, second);
    }
};

struct ReceiverDamper {
    float remaining{}, step{}, loss{};
    bool asleep{true}; // Both banks have been cleared.
};
// Four passive modes per SIMD vector. The short and long bridges can
// excite each other through the body, most strongly on their own side.
struct Passive : PassiveModes {
    void tune(int k, int start, float dt) {
        for (int lane = 0; lane < 4; ++lane) {
            int n = start + lane;
            float f = partial(fundamental(k), stiffness(k), n);
            if (f > 16000)
                break;
            float a = std::exp(-(0.625f + f * 0.0004f + 0.014f * n) * dt);
            simd::set(c, lane, a * std::cos(2 * pi * f * dt));
            simd::set(s, lane, a * std::sin(2 * pi * f * dt));
            const float notch = std::log2(f / 172.f) / .51f;
            const float peak = std::log2(f / 640.f) / .85f;
            simd::set(drive, lane, (1 - .29f * std::exp(-.5f * notch * notch))
                                 * dt * 1.56f / std::pow(float(n), .65f)
                                 * (1 + .27f * std::exp(-.5f * std::pow(peak, 2.f))));
        }
    }
    bool silent() const {
        dsp::Vec4 energy = _mm_add_ps(_mm_mul_ps(x, x), _mm_mul_ps(v, v));
        return _mm_movemask_ps(_mm_cmpgt_ps(energy, _mm_set1_ps(1.e-24f))) == 0;
    }
    dsp::Vec4 next(dsp::Vec4 input, dsp::Vec4 damper) {
        dsp::Vec4 q = _mm_add_ps(v, _mm_mul_ps(input, drive));
        v = _mm_mul_ps(_mm_sub_ps(_mm_mul_ps(c, q), _mm_mul_ps(s, x)), damper);
        x = _mm_mul_ps(_mm_add_ps(_mm_mul_ps(s, q), _mm_mul_ps(c, x)), damper);
        return v;
    }
};

// The bank owns only passive modes and damper travel. It consumes the
// instantaneous field from the active strings and has no speaker feedback.
struct Receivers {
    std::array<std::array<Passive, 2>, 88> sympathetic{};
    std::array<ReceiverDamper, 88> receiver{};
    BridgeLoad load;

    Receivers(int rate, float dt) : load(rate) {
        for (int i = 0; i < 88; ++i) {
            int k = i + 21;
            receiver[i] = {0, damperStep(k, dt), damperLoss(k, dt)};
            sympathetic[i][0].tune(k, 1, dt);
            sympathetic[i][1].tune(k, 5, dt);
        }
    }
    void reset() {
        load.reset();
        for (int k = 0; k < 88; ++k)
            stop(k);
    }
    void arm(int index, float speed) {
        receiver[index].remaining = damperLift(speed);
    }
    void stop(int index) {
        receiver[index].remaining = 0;
        receiver[index].asleep = true;
        for (auto &p : sympathetic[index])
            p.x = p.v = _mm_setzero_ps();
    }

    // Filter the unresolved reaction in place for both the body and
    // the receivers. Never feed it back to the hammer in this model.
    // The caller splits at every sleep checkpoint with a closed rail.
    void block(BridgeField &bridge, std::array<Damper, 88> &dampers,
               const float *lift, int n, bool railActive, bool wide, float *sym, float *symBass,
               bool checkpoint = true) {
        int openCourses = 0;
        float excess[BridgeField::frames]{};
        for (int k = 0; k < firstUndamped - 21; ++k) {
            auto &state = receiver[k];
            if (dampers[k].raised()) {
                ++openCourses;
                auto &finger = dampers[k].finger;
                if (finger.support > 0) {
                    // The latch holds the damper, but does not hold the key.
                    for (int i = 0; i < n; ++i)
                        finger.advance(state.remaining, state.step, true);
                } else {
                    settleDamper(state.remaining, state.step, n);
                }
                continue;
            }
            // Include a key in flight until it meets the rail. Preview
            // here, advancing the actual state once in the receiver loop.
            float remaining = state.remaining;
            auto finger = dampers[k].finger;
            for (int i = 0; i < n && remaining > 0; ++i)
                excess[i] += std::max(0.f, finger.advance(remaining, state.step, false) - lift[i]);
        }
        // Scale the distributed hammer impulse with the fraction of
        // dampers lifted. An isolated held key retains pitch selectivity.
        const float opening = openCourses / float(firstUndamped - 21);
        ReceiverSupport onRail, held, falling[2];
        for (int i = 0; i < n; ++i) {
            onRail.set(i, lift[i]);
            held.set(i, 1);
            const float area = unit(mix(opening, 1.f, lift[i]) + excess[i] / (firstUndamped - 21));
            auto &upper = bridge.upper[i];
            upper = load.next(upper);
            bridge.contact[i] += 3.f * upper;
            bridge.contact[i] *= .036f * area;
        }
        // Queue in key order. A falling damper needs its own support until
        // both courses have consumed the block. Short blocks stay on SSE.
        ReceiverInput jobs[2];
        int pending = 0;
        // Project bridge motion onto the passive strings without creating
        // a feedback loop through the output transfer function.
        // The drop in Q at damper contact is continuous for partial pedal positions.
        for (int k = 0; k < 88; ++k) {
            auto &key = dampers[k];
            bool free = key.raised();
            auto &bank = sympathetic[k];
            auto &damper = receiver[k];
            // Even a silent bank may still be held up by the pedal. Avoid
            // losing the first closed sample at a sleep checkpoint.
            if (key.seat.waiting && (free || damper.remaining == 0))
                key.seat.follow(n, free ? nullptr : lift);
            if (!free && damper.remaining == 0) {
                // Only the lift at this instant decides retirement. A later
                // lift in the block may wake the string, starting from zero.
                if (!damper.asleep && checkpoint && lift[0] == 0 && bank[0].silent() && bank[1].silent())
                    stop(k);
                if (damper.asleep && !railActive)
                    continue;
            }
            damper.asleep = false;
            const float location = 1 - ease((k - 14.f) / 16.f);
            const auto *support = free ? &held : &onRail;
            if (!free && damper.remaining > 0) {
                for (int i = 0; i < n; ++i)
                    falling[pending].set(i, std::max(lift[i], key.finger.advance(damper.remaining, damper.step, false)));
                support = &falling[pending];
                if (key.seat.waiting)
                    key.seat.follow(n, damper.remaining == 0 ? support->height : nullptr);
            }
            if (wide && n >= 8) {
                jobs[pending++] = {&bank[0], &bank[1], support, bridge.local[k].data(), location, damper.loss};
                if (pending == 2) {
                    receiveAVX(jobs, pending, bridge, n, sym, symBass);
                    pending = 0;
                }
                continue;
            }
            const float position = 2 * location - 1;
            for (int i = 0; i < n; ++i) {
                dsp::Vec4 damp = _mm_set1_ps(1 - damper.loss * support->pressure[i]);
                const float own = bridge.local[k][i];
                const float remote = bridge.common[i] - own;
                const float gradient = bridge.contrast[i] - position * own;
                // Account separately for unresolved modes of this course.
                const float h = support->clearance[i];
                dsp::Vec4 force = _mm_set1_ps(support->height[i] * bridge.contact[i] + h * remote
                                      + h * (.18f * position * gradient) + h * (.385f * own));
                const float pressure = dsp::sum4(_mm_add_ps(bank[0].next(force, damp), bank[1].next(force, damp)));
                sym[i] += pressure;
                symBass[i] += location * pressure;
            }
        }
        if (pending)
            receiveAVX(jobs, pending, bridge, n, sym, symBass);
    }
};
} // namespace piano::physics
