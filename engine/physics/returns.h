#pragma once
#include "dsp/modal.h"
#include "physics/bridge.h"
#include "physics/termination.h"
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>

namespace piano::physics {
// The frame and undamped lengths ring after the short key-bed impulse.
// Four resonances share an update, with spatial weights at the two pickups.
struct Frame {
    dsp::Vec4 x{}, v{}, c{}, s{}, side{}, level{};
    void tune(int i, float f, float dt) {
        float loss = f < 1200 ? 5.45f + .017f * f : 2.7f + .00035f * f;
        tune(i, f, dt, loss, 1 / std::sqrt(1 + f * f / 270000.f), .73f * std::sin(.021f * f));
    }
    void tune(int i, float f, float dt, float loss, float gain, float width) {
        float a = std::exp(-dt * loss);
        simd::set(c, i, a * std::cos(2 * pi * f * dt));
        simd::set(s, i, a * std::sin(2 * pi * f * dt));
        simd::set(side, i, width);
        simd::set(level, i, gain);
    }
    dsp::Vec4 next() {
        dsp::Vec4 q = _mm_add_ps(_mm_mul_ps(c, x), _mm_mul_ps(s, v));
        v = _mm_sub_ps(_mm_mul_ps(c, v), _mm_mul_ps(s, x));
        x = q;
        return _mm_mul_ps(v, level);
    }
};
// A progressive handover from weighted dampers to the lighter upper
// action. The treble keys still return after the last damper.
inline float trebleReturn(int k) {
    return ease((k - 70.f) / 18.f);
}
// The case also responds when a descending damper reaches the rail or
// the strings. This is distinct from the light key-return noise. Keep
// the flight alive independently of the lifetime of a sounding string.
struct DamperReturn {
    struct Flight {
        dsp::Vec4 impulse{};
        float remaining{}, step{}, cushion{}, dwell{}, transferred{};
    };
    std::array<Flight, firstUndamped - 21> flights{};
    Frame ring, transfer, rise;
    dsp::Vec4 recent{}, energy[BridgeField::frames]{};
    float memory{}, dwellStep{};

    void init(float dt) {
        constexpr float hz[] = {59.2f, 99.7f, 121.8f, 151.8f};
        constexpr float loss[] = {11, 15, 16, 17};
        constexpr float side[] = {-.26f, .13f, -.30f, .27f};
        for (int i = 0; i < 4; ++i) {
            ring.tune(i, hz[i], dt, loss[i], 1, side[i]);
            transfer.tune(i, hz[i], dt, loss[i] + 11, 1, side[i]);
            rise.tune(i, hz[i], dt, loss[i] + 22, 1, side[i]);
        }
        for (int k = 21; k < firstUndamped; ++k) {
            auto &key = flights[k - 21];
            key.step = damperStep(k, dt);
            key.cushion = .14f + .4f * ease((k - 57.f) / 14.f);
        }
        memory = std::exp(-dt / .004f);
        dwellStep = dt / .002f;
    }
    void reset() {
        recent = ring.x = ring.v = transfer.x = transfer.v = rise.x = rise.v = _mm_setzero_ps();
        for (auto &key : flights)
            key.remaining = 0;
    }
    void arm(int k, float speed) {
        if (k >= firstUndamped)
            return;
        auto &key = flights[k - 21];
        // A restrike catches a falling damper. Cap the unconstrained
        // impulse at forte, then account for support at contact.
        key.remaining = damperLift(speed);
        key.dwell = key.transferred = 0;
        float position = (.74f + .26f * ease((k - 43.f) / 12.f)) * (1 - trebleReturn(k));
        position *= 1 - .32f * ease((k - 62.f) / 8.f);
        float amount = .0064f * std::min(1.6f, std::pow(speed / 1.54f, .9f)) * position;
        const float low = 1 - ease((k - 43.f) / 14.f), high = ease((k - 54.f) / 10.f);
        const float middle = ease((k - 41.f) / 14.f);
        const float tip = .36f + .64f * ease((k - 48.f) / 15.f);
        dsp::Vec4 shape = _mm_setr_ps(.62f + .38f * low, (1.08f - .60f * high) * middle,
                              (.56f + .30f * high) * middle, (.43f + .67f * high) * tip);
        key.impulse = _mm_mul_ps(shape, _mm_set1_ps(amount));
    }
    void cancel(int k) {
        if (k < firstUndamped)
            flights[k - 21].remaining = 0;
    }
    void collect(const std::array<Damper, 88> &dampers, const float *lift, int n) {
        std::fill_n(energy, n, _mm_setzero_ps());
        for (size_t k = 0; k < flights.size(); ++k) {
            auto &key = flights[k];
            if (dampers[k].raised()) {
                settleDamper(key.remaining, key.step, n);
                continue;
            }
            if (key.remaining == 0)
                continue;
            auto finger = dampers[k].finger;
            for (int i = 0; i < n; ++i) {
                // Sample the actual moving rail at the first crossing.
                // In particular, pedal and key events can share a sample.
                // A damper released from the latch may only graze the lever
                // just before seating. Transfer the slowing effect over 2 ms
                // of supported travel, instead of switching on its last frame.
                if (finger.support > 0 && finger.support >= key.remaining)
                    key.dwell = std::min(1.f, key.dwell + dwellStep);
                const float height = finger.advance(key.remaining, key.step, false);
                if (height > lift[i])
                    continue;
                // A grazing touch on a retreating rail need not consume
                // the whole guided return. Use a smooth compression zone
                // (8% of travel, assumed). Charge only new overlap
                // and spend any balance on final seating. A free return
                // retains the original first-crossing impulse.
                float fraction = 1;
                if (key.remaining > 0 && finger.speedRatio < 1) {
                    fraction = unit(ease((lift[i] - height) / .08f));
                    if (fraction <= key.transferred)
                        continue;
                }
                float drive = (1 - lift[i]) * (1 - key.cushion * lift[i]);
                if (key.dwell > 0)
                    drive *= mix(1.f, finger.speedRatio, ease(key.dwell));
                const dsp::Vec4 force = _mm_mul_ps(key.impulse, _mm_set1_ps(drive));
                const dsp::Vec4 part = _mm_set1_ps(fraction - key.transferred);
                energy[i] = _mm_add_ps(energy[i], _mm_mul_ps(_mm_mul_ps(force, force), part));
                key.transferred = fraction;
                if (fraction < 1)
                    continue;
                key.remaining = 0;
                break;
            }
        }
    }
    dsp::Vec4 next(int i) {
        if (_mm_movemask_ps(_mm_cmpgt_ps(energy[i], _mm_setzero_ps()))) {
            // Chord releases share four modes. Add only the increment in
            // the norm of recent impulses to avoid coherent pile-up.
            const dsp::Vec4 norm = _mm_sqrt_ps(_mm_add_ps(_mm_mul_ps(recent, recent), energy[i]));
            const dsp::Vec4 delta = _mm_sub_ps(recent, norm);
            recent = norm;
            ring.x = _mm_add_ps(ring.x, delta);
            transfer.x = _mm_add_ps(transfer.x, delta);
            rise.x = _mm_add_ps(rise.x, delta);
        }
        recent = _mm_mul_ps(recent, _mm_set1_ps(memory));
        // e^(-loss*t) (1 - e^(-11*t))^2 gives each resonant impulse
        // zero initial amplitude and slope without an envelope restart.
        const dsp::Vec4 y = transfer.next();
        return _mm_sub_ps(_mm_add_ps(ring.next(), rise.next()), _mm_add_ps(y, y));
    }
};

// Low-frequency motion shared by the key bed and case. The response
// starts at zero and develops over several cycles before dying away.
struct Keybed {
    Frame ring, rise;
    float recent{}, rebound{}, release{};
    static constexpr int start = 71;
    // A key can be caught before the back-rail felt is reached.
    // Pending landings have sample resolution and do not depend on
    // the lifetime of their string voices or on pedal support.
    static constexpr float pulseFloor = .00028f;
    static constexpr float freeTravel = .036f;
    using Mask = std::uint64_t;
    static_assert(109 - start <= 64);
    std::array<int, 109 - start> countdown{};
    std::array<float, 109 - start> speedRatio{};
    Mask returning{};
    int travel{};
    float sampleRate{};
    void cancel(int midi) {
        if (midi >= start)
            returning &= ~(Mask(1) << (midi - start));
    }
    void arm(int midi, float delay = 0) {
        if (midi < start)
            return;
        const auto index = midi - start;
        // Assume the same travel distance. The longer transit reduces
        // velocity at the back rail, independently of the pedal and latch.
        countdown[index] = travel;
        speedRatio[index] = 1;
        if (delay > 0) {
            countdown[index] += int(std::lround(delay * sampleRate));
            speedRatio[index] = freeTravel / (freeTravel + delay);
        }
        returning |= Mask(1) << index;
    }
    void collect(Mask *events, int frames) {
        for (auto bits = returning; bits; bits &= bits - 1) {
            const int i = std::countr_zero(bits);
            if (countdown[i] < frames) {
                events[countdown[i]] |= Mask(1) << i;
                returning &= ~(Mask(1) << i);
            } else {
                countdown[i] -= frames;
            }
        }
    }
    void init(float dt) {
        travel = int(std::lround(freeTravel / dt));
        sampleRate = 1.f / dt;
        speedRatio.fill(1.f);
        auto mode = [&](int i, float hz, float loss, float weight, float side) {
            ring.tune(i, hz, dt, loss, weight, side);
            rise.tune(i, hz, dt, loss + 31.f, weight, side);
        };
        mode(0, 86.1f, 7.55f, 1.f, -.4f);
        mode(1, 108.3f, 14.3f, 1.03f, -.08f);
        mode(2, 67.f, 11.5f, .66f, -.72f);
        mode(3, 130.f, 14.5f, .85f, -.58f);
        release = std::exp(-dt / .004f);
    }
    void reset() {
        returning = 0;
        recent = rebound = 0;
        ring.x = ring.v = rise.x = rise.v = _mm_setzero_ps();
    }
    void excite(int key, float speed) {
        if (key <= 43 || key >= 84 || speed <= .44f)
            return;
        const float drive = .00925f * ease((key - 43.f) / 11.f) * (1 - ease((key - 69.f) / 15.f)) *
                            ease((speed - .44f) / 1.05f) * std::pow(speed / 3.65f, 1.15f);
        // Different points of impact do not apply perfectly coherent forces.
        // Add just the increment in the norm of recent strikes. A simultaneous
        // chord thus excites the modes with the root of the summed energies.
        const float next = std::sqrt(recent * recent + drive * drive);
        const dsp::Vec4 impulse = _mm_set1_ps(next - recent);
        recent = next;
        ring.x = _mm_add_ps(ring.x, impulse);
        rise.x = _mm_add_ps(rise.x, impulse);
    }
    float settle(int key, float pulse) {
        // The key tail meets the back rail. Its reaction has the opposite
        // sign from a strike. Use a separate short energy memory so that
        // a simultaneous release cannot suppress the next attack.
        float drive = pulse * .84f * trebleReturn(key) * unit((pulse - pulseFloor) / .001f);
        if (key >= start && speedRatio[key - start] < 1)
            drive *= speedRatio[key - start];
        if (drive <= 0)
            return 0;
        const float norm = std::sqrt(rebound * rebound + drive * drive);
        const float delta = rebound - norm;
        rebound = norm;
        const dsp::Vec4 impulse = _mm_set1_ps(delta);
        ring.x = _mm_add_ps(ring.x, impulse);
        rise.x = _mm_add_ps(rise.x, impulse);
        return delta;
    }
    dsp::Vec4 next() {
        rebound *= release;
        recent *= release;
        return _mm_sub_ps(ring.next(), rise.next());
    }
};
} // namespace piano::physics
