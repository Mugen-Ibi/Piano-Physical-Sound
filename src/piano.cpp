#include "piano.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <immintrin.h>
#include <numbers>
#include <stdexcept>
#include <vector>

namespace piano {
namespace {
constexpr float pi = std::numbers::pi_v<float>;
constexpr int quantum = 64;
using V = __m128;
inline V splat(float x) {
    return _mm_set1_ps(x);
}
float sum(V x) {
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
float unit(float v) {
    return std::clamp(v, 0.f, 1.f);
}
float mix(float a, float b, float t) {
    return a + (b - a) * t;
}
template <size_t N> float curve(int key, const float (&values)[N]) {
    float u = (key - 21) / 12.f;
    size_t i = std::min(size_t(u), N - 2);
    return mix(values[i], values[i + 1], unit(u - i));
}
float fundamental(int k) {
    float stretch = curve(k, {-17.f, -9.f, -4.f, -1.5f, 0.f, 3.f, 10.f, 26.f, 42.f});
    return 440.f * std::exp2((k - 69 + stretch / 100.f) / 12.f);
}
float stiffness(int k) {
    // Interpolate stiffness in log space, since string length changes by ratios.
    float logB = curve(k, {-8.04f, -8.87f, -8.86f, -8.35f, -7.202f, -6.27f, -5.16f, -4.28f, -3.68f});
    // The scaling law changes near the transition to plain wire.
    logB -= .28f * unit((k - 44.f) / 4.f) * unit((57.f - k) / 6.f);
    return std::exp(logB);
}
// Smooth residual board mobility on a 1/6 octave grid starting at C1.
// The same curve applies to every partial of every string.
float mobility(float hz) {
    constexpr float gain[] = {-2.2f, -.6f, -1.9f, -1.8f, -1.3f, -1.9f, -3.6f, -.7f, -.3f,  .9f, 2.7f,
                              3.f,   -.8f, .3f,   1.3f,  2.3f,  -2.8f, -2.2f, .7f,  2.3f,  1.f, 2.6f,
                              .2f,   .1f,  -1.f,  .3f,   -.4f,  -3.1f, -.7f,  2.9f, -2.2f, .7f, 3.25f,
                              -1.f,  .3f,  .9f,   .7f,   .4f,   .8f,   1.f,   0.f};
    float slot = std::clamp(6 * std::log2(hz / 32.703f), 0.f, 40.f);
    int i = std::min(39, int(slot));
    return std::pow(10.f, .05f * mix(gain[i], gain[i + 1], slot - i));
}
float partial(float f, float b, int n) {
    return f * n * std::sqrt((1 + b * n * n) / (1 + b));
}
// Four adjacent partials per lane group. Coordinates are [omega*q, q'] (m/s).
struct alignas(64) Group {
    V x[3], v[3], c[3], s[3];
    V commonLoss, pickup, hPickup, side;
    V hx, hv, hc, hs;
    V impulse, shape, hProjection;
    V contactBand, basePickup, baseSide, baseHPickup;
};

struct Key {
    std::array<Group, 24> g{};
    int count{}, strings{}, midi{};
    float dt{}, mass{}, hardness{}, power{}, dtInvMass{}, pan{}, dampRate{}, treble{}, hysteresis{};
    float xh{}, vh{}, stiffnessN{}, compression{}, compliance{}, pedalLoss{}, quiet{}, across{};
    // Second tangential unison component, resolved only on the fundamental.
    float bx{}, bv{}, bc{}, bs{}, bShape{}, bPickup{}, retreat{};
    int contact{}, life{};
    bool held{}, latched{}, alwaysOpen{};
    void init(int k, float rate) {
        midi = k;
        dt = 1 / rate;
        float f = fundamental(k), b = stiffness(k), t = (k - 21) / 87.f;
        strings = k < 29 ? 1 : k < 41 ? 2 : 3;
        alwaysOpen = k >= 89;
        pan = (t - .49f) * .54f;
        treble = unit((k - 62.f) / 10.f);
        hysteresis = mix(.12f, .03f, treble);
        mass = mix(.012f, .0037f, t) * (1 - .6f * treble);
        float bassK = curve(k, {57.f, 94.f, 172.f, 276.f, 490.f, 800.f, 1600.f, 3500.f, 5000.f});
        hardness = std::exp(mix(std::log(bassK), std::log(130.f * std::pow(f / 1000.f, 1.35f)), treble));
        power = mix(mix(2.35f, 3.05f, t), 1.24f, treble);
        float tension = curve(k, {780.f, 760.f, 710.f, 700.f, 690.f, 680.f, 660.f, 640.f, 630.f});
        float length = std::min(1.99f * std::exp(-.013f * (k - 21)), 390.f * std::pow(f, -.965f));
        // Fundamental fixes linear density at the chosen speaking length and tension.
        float modalMass = tension * (1 + b) / (8 * f * f * length);
        dtInvMass = dt / (strings * modalMass);
        compliance = dt * dt / mass;
        dampRate = dt * (16.f + 32.f * t);
        float detune = curve(k, {.42f, .58f, .89f, 1.16f, .96f, .29f, .13f, .06f, .05f}) *
                       (1 + .09f * std::sin(1.73f * k));
        float point = .137f - .051f * t * t;
        float trim = curve(k, {.146f, .183f, .186f, .225f, .265f, .23f, .21f, .163f, .14f});
        // Additional loss through the bridge for motion normal to the board.
        float normal = curve(k, {0.f, .18f, .34f, .63f, 2.35f, 3.26f, .39f, 1.64f, 3.12f});
        float pooled = curve(k, {.024f, .059f, .125f, .132f, .158f, .248f, .17f, .086f, .067f});
        trim *= curve(k, {.87f, .83f, .90f, .89f, 1.25f, 1.07f, .72f, .385f, .26f});
        if (k < 29)
            trim *= 1 + .4f * unit((k - 23.f) / 5.f);
        if (k >= 29 && k <= 40)
            trim *= 1 - .12f * unit((35.f - k) / 6.f) + .13f * unit((k - 36.f) / 4.f);
        for (int n = 1; n <= 96; ++n) {
            float fn = partial(f, b, n);
            if (fn > std::min(.38f * rate, 16000.f))
                break;
            auto &z = g[(n - 1) / 4];
            int i = (n - 1) % 4;
            count = (n + 3) / 4;
            float width = (.004f + .004f * treble) / length;
            float first = n == 1 ? pooled : std::min(pooled, .152f);
            float cross = first + (.28f - first) * unit((fn - 950.f) / 1600.f) * unit((n - 1.f) / 6.f);
            float shape = std::sin(pi * n * point) * std::exp(-.5f * std::pow(pi * width * n, 2.f));
            float proj = shape / (2 * pi * fn * strings);
            z.shape.m128_f32[i] = proj * (1 - cross);
            z.impulse.m128_f32[i] = shape * dtInvMass;
            // Amplitude loss in s^-1. High partials have shorter lifetimes.
            float loss = .15f + .00027f * fn + 1.6e-8f * fn * fn + .0011f * n;
            float bridge = (.4f + .00039f * fn + 9.e-8f * fn * fn) *
                           (.97f + .21f * std::cos(.023f * fn) / (1 + fn / 1500.f));
            bridge *= curve(k, {.45f, .82f, 1.31f, 1.72f, 1.6f, 1.2f, .91f, .58f, .47f});
            bridge += normal / std::pow(float(n), .36f);
            if (strings == 1) {
                loss += .55f * bridge;
                bridge *= .45f;
            }
            z.commonLoss.m128_f32[i] = (1 - std::exp(-dt * bridge)) / strings;
            // The less mobile polarization is shared by the strings of this
            // key. Its state is stored per string in strike-axis coordinates.
            float split = (.28f + .0017f * std::min(fn, 1200.f)) * (.91f + .27f * std::cos(.043f * fn));
            float fraction = n == 1 ? curve(k, {0.f, 0.f, 0.f, 0.f, .075f, .318f, .143f, .16f, .14f}) : 0;
            float separation = curve(k, {1.f, 1.f, 1.f, 1.f, 1.84f, 1.89f, 1.15f, 1.31f, 1.4f}) *
                               (1 + .046f * std::sin(k * 1.13f));
            if (n == 1) {
                float center = curve(k, {.2f, .26f, .37f, .51f, .75f, .56f, 1.78f, 1.62f, 1.62f});
                split = mix(split, center + fraction * separation, unit((k - 42.f) / 20.f));
            }
            float slowRate = curve(k, {.23f, .21f, .29f, .402f, .76f, .96f, 1.23f, 1.05f, 1.03f});
            float hr = std::exp(-dt * (slowRate + .00029f * (fn - f)));
            float hw = 2 * pi * (fn + split) * dt;
            z.hc.m128_f32[i] = hr * std::cos(hw);
            z.hs.m128_f32[i] = hr * std::sin(hw);
            if (fraction > 0) {
                float angle = hw - 2 * pi * separation * dt;
                bc = hr * std::cos(angle);
                bs = hr * std::sin(angle);
                bShape = proj * strings * cross * fraction;
                compliance += bs * z.impulse.m128_f32[i] * bShape;
            }
            z.hProjection.m128_f32[i] = proj * strings * cross * (1 - fraction);
            compliance += z.hs.m128_f32[i] * z.impulse.m128_f32[i] * z.hProjection.m128_f32[i];
            float r = std::exp(-dt * loss);
            for (int j = 0; j < strings; ++j) {
                float d = (j - .5f * (strings - 1)) * detune * (j == 0 ? 1.09f : .94f);
                // Avoid a perfectly correlated notch sweeping through every overtone.
                // Upper modes share the bridge and exhibit smaller relative splits.
                float locking = std::pow(float(n), -.85f * unit((k - 30.f) / 21.f));
                if (n > 1)
                    d *= locking * (1 + .108f * std::sin(float(n * j + k + 3 * n)));
                float w = 2 * pi * fn * std::exp2(d / 1200.f) * dt;
                z.c[j].m128_f32[i] = r * std::cos(w);
                z.s[j].m128_f32[i] = r * std::sin(w);
                compliance += z.s[j].m128_f32[i] * z.impulse.m128_f32[i] * z.shape.m128_f32[i];
            }
            z.contactBand.m128_f32[i] = unit((fn - 400.f) / 1570.f) * unit((n - 1.f) / 1.4f);
            // Transverse bridge force T*dq/dx; regularized high-frequency radiation.
            float impedance = tension / (2 * f * length);
            float radiation = fn / std::sqrt(fn * fn + 175.f * 175.f);
            radiation *= mix(.42f, 1.f, unit((fn - 68.f) / 50.f));
            // Smooth residual mobility above the sparsely resolved board modes.
            radiation *= 1 + (.19f * std::sin(.0137f * fn) + .15f * std::sin(.037f * fn)) /
                                 (1 + std::pow(fn / 730.f, 3.f));
            float waist = curve(k, {0.f, .14f, .47f, 1.35f, .45f, 0.f, 0.f, 0.f, 0.f});
            radiation *= 1 + waist * unit((fn - 275.f) / 645.f);
            radiation *= mobility(fn);
            radiation *= 1.f - .14f * unit((n - 1.f) / 4.f) * unit((fn - 1550.f) / 600.f) *
                                   unit((k - 30.f) / 8.f) * unit((66.f - k) / 9.f);
            float roll = 1.f / std::sqrt(1 + std::pow(fn / 3200.f, 2.f));
            roll *= std::pow(float(n), -1.05f * unit((k - 66.f) / 13.f));
            if (n == 2)
                roll *= 1 + .70f * std::exp(-.5f * std::pow((k - 68.f) / 3.1f, 2.f));
            if (fn > 1700 && n > 1)
                roll *= 1 - .37f * unit((fn - 1700.f) / 800.f);
            z.pickup.m128_f32[i] = trim * .041f * impedance * roll * radiation * ((n & 1) ? 1.f : -1.f) /
                                   std::sqrt(1 + b * n * n);
            float pickup = z.pickup.m128_f32[i];
            z.pickup.m128_f32[i] *= 1 - cross;
            if (n == 1)
                bPickup = pickup * strings * cross * fraction;
            z.hPickup.m128_f32[i] = pickup * strings * cross * (1 - fraction);
            z.side.m128_f32[i] =
                pickup * (.45f + .12f * std::cos(.011f * fn)) * std::cos(.49f * (n - 1)) * (1 - cross);
            z.basePickup.m128_f32[i] = z.pickup.m128_f32[i];
            z.baseHPickup.m128_f32[i] = z.hPickup.m128_f32[i];
            z.baseSide.m128_f32[i] = z.side.m128_f32[i];
        }
    }
    float transmission{}, targetTransmission{}, ramp{};
    int blend{};
    void updateTransmission() {
        V scale = splat(transmission);
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V gain = _mm_add_ps(splat(1), _mm_mul_ps(scale, z.contactBand));
            z.pickup = _mm_mul_ps(z.basePickup, gain);
            z.hPickup = _mm_mul_ps(z.baseHPickup, gain);
            z.side = _mm_mul_ps(z.baseSide, gain);
        }
    }
    void reset() {
        for (auto &z : g) {
            z.hx = z.hv = _mm_setzero_ps();
            for (int j = 0; j < 3; ++j)
                z.x[j] = z.v[j] = _mm_setzero_ps();
        }
        contact = life = 0;
        bx = bv = 0;
        quiet = pedalLoss = 0;
        held = latched = false;
    }
    float strike(int velocity, float soft, float brightness) {
        float u = velocity / 127.f;
        float touch = curve(midi, {1.98f, 2.01f, 2.11f, 2.14f, 2.35f, 2.43f, 2.68f, 2.57f, 2.49f});
        vh = (.085f + 5.7f * std::pow(u, touch)) * (1 - .24f * soft);
        held = true;
        V y = _mm_setzero_ps();
        // Approximate velocity-dependent upper-partial transmission without
        // changing the hammer's effective mass. Smooth changes on restrikes.
        float pp = curve(midi, {-.05f, .09f, -.33f, -1.14f, -1.68f, -.57f, .35f, 0.f, 0.f});
        float mf = curve(midi, {-1.19f, -1.3f, -1.5f, -1.52f, -.96f, -.4f, -.24f, 0.f, 0.f});
        float ff = curve(midi, {1.25f, .46f, -.77f, -.65f, .66f, 1.17f, .93f, .6f, .45f});
        float exponent = velocity <= 76 ? mix(pp, mf, unit((velocity - 32.f) / 44.f))
                                        : mix(mf, ff, unit((velocity - 76.f) / 40.f));
        targetTransmission = std::exp2(exponent) - 1;
        if (life) {
            blend = int(.003f / dt);
            ramp = (targetTransmission - transmission) / blend;
        } else {
            blend = 0;
            transmission = targetTransmission;
            updateTransmission();
        }
        for (int i = 0; i < count; ++i) {
            V q = g[i].x[0];
            for (int j = 1; j < strings; ++j)
                q = _mm_add_ps(q, g[i].x[j]);
            y = _mm_add_ps(y, _mm_mul_ps(q, g[i].shape));
            y = _mm_add_ps(y, _mm_mul_ps(g[i].hx, g[i].hProjection));
        }
        xh = sum(y) + bShape * bx;
        retreat = 0;
        compression = 0;
        float compaction = 1 + (.19f + .55f * (1 - treble)) * std::max(0.f, (u - .6f) * 2.5f);
        stiffnessN = hardness * std::pow(brightness, mix(3.f, .45f, treble)) * (1 - .54f * soft) * compaction;
        contact = int(.025f / dt);
        life = int(25.f / dt);
        quiet = pedalLoss = 0;
        // The first non-zero force follows from the free-flight prediction.
        return vh;
    }
    // Once the hammer is in free flight the damped rotations and common
    // bridge loss cannot increase the modal two-norm. Cauchy-Schwarz gives
    // a conservative upper bound on every future contact-point excursion.
    template <int S> float reach() const {
        V total = _mm_setzero_ps(), sign = splat(-0.f);
        auto square = [](V x) { return _mm_mul_ps(x, x); };
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V e = _mm_setzero_ps();
            for (int j = 0; j < S; ++j)
                e = _mm_add_ps(e, _mm_add_ps(square(z.x[j]), square(z.v[j])));
            V a = _mm_sqrt_ps(_mm_mul_ps(e, splat(float(S))));
            V h = _mm_sqrt_ps(_mm_add_ps(square(z.hx), square(z.hv)));
            total = _mm_add_ps(total, _mm_mul_ps(a, _mm_andnot_ps(sign, z.shape)));
            total = _mm_add_ps(total, _mm_mul_ps(h, _mm_andnot_ps(sign, z.hProjection)));
        }
        return 1.e-7f + 1.001f * (sum(total) + std::abs(bShape) * std::sqrt(bx * bx + bv * bv));
    }
    // Eliminate the linear string modes before solving the unilateral contact.
    // For an impulse F*dt, next compression is freeCompression - compliance*F.
    template <int S> float hammer() {
        V projection = _mm_setzero_ps();
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V q = _mm_setzero_ps();
            for (int j = 0; j < S; ++j)
                q = _mm_add_ps(q, _mm_add_ps(_mm_mul_ps(z.c[j], z.x[j]), _mm_mul_ps(z.s[j], z.v[j])));
            projection = _mm_add_ps(projection, _mm_mul_ps(q, z.shape));
            V h = _mm_add_ps(_mm_mul_ps(z.hc, z.hx), _mm_mul_ps(z.hs, z.hv));
            projection = _mm_add_ps(projection, _mm_mul_ps(h, z.hProjection));
        }
        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;
        float midpoint = .5f * (freeCompression + compression);
        float force = 0;
        if (midpoint > 0) {
            float lo = 0, hi = std::min(950.f, 2 * midpoint / compliance);
            for (int it = 0; it < 7; ++it) {
                float mm = 1000 * (midpoint - .5f * compliance * force);
                float rate = (freeCompression - compression - compliance * force) / dt;
                float damp = std::clamp(1 + hysteresis * rate, .18f, 1.9f);
                float spring = stiffnessN * std::pow(std::max(mm, 0.f), power);
                float residual = spring * damp - force;
                if (std::abs(residual) < .00002f)
                    break;
                if (residual < 0)
                    hi = force;
                else
                    lo = force;
                float slope = 1 + spring * compliance *
                                      (500 * power * damp / std::max(.00001f, mm) +
                                       (damp > .18f && damp < 1.9f ? hysteresis / dt : 0.f));
                float candidate = force + residual / slope;
                force = candidate > lo && candidate < hi ? candidate : .5f * (lo + hi);
            }
        }
        vh -= dt * force / mass;
        xh += vh * dt;
        if (force > 0)
            retreat = 0;
        if (--contact > 0 && vh < 0 && force == 0) {
            if (retreat == 0)
                retreat = reach<S>();
            if (xh < -retreat)
                contact = 0;
        }
        return force;
    }
    template <int S, bool impact> float step(float damper) {
        V force = splat(impact ? hammer<S>() : 0.f);
        V out = _mm_setzero_ps(), y = out, lateral = out;
        V damp = splat(1 - damper);
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V tx = _mm_setzero_ps(), tv = tx;
            V nx[S], nv[S];
            V impulse = _mm_setzero_ps();
            if constexpr (impact)
                impulse = _mm_mul_ps(force, z.impulse);
            for (int j = 0; j < S; ++j) {
                V x = z.x[j], v = z.v[j];
                if constexpr (impact)
                    v = _mm_add_ps(v, impulse);
                nx[j] = _mm_add_ps(_mm_mul_ps(z.c[j], x), _mm_mul_ps(z.s[j], v));
                nv[j] = _mm_sub_ps(_mm_mul_ps(z.c[j], v), _mm_mul_ps(z.s[j], x));
                tx = _mm_add_ps(tx, nx[j]);
                tv = _mm_add_ps(tv, nv[j]);
            }
            V leakX = _mm_mul_ps(tx, z.commonLoss), leakV = _mm_mul_ps(tv, z.commonLoss);
            for (int j = 0; j < S; ++j) {
                z.x[j] = _mm_mul_ps(damp, _mm_sub_ps(nx[j], leakX));
                z.v[j] = _mm_mul_ps(damp, _mm_sub_ps(nv[j], leakV));
            }
            V v = z.hv;
            if constexpr (impact)
                v = _mm_add_ps(v, impulse);
            V h = _mm_add_ps(_mm_mul_ps(z.hc, z.hx), _mm_mul_ps(z.hs, v));
            V hv = _mm_sub_ps(_mm_mul_ps(z.hc, v), _mm_mul_ps(z.hs, z.hx));
            z.hv = _mm_mul_ps(damp, hv);
            z.hx = _mm_mul_ps(damp, h);
            if constexpr (impact) {
                y = _mm_add_ps(y, _mm_mul_ps(tx, z.shape));
                y = _mm_add_ps(y, _mm_mul_ps(h, z.hProjection));
            }
            out = _mm_add_ps(out, _mm_mul_ps(tx, z.pickup));
            out = _mm_add_ps(out, _mm_mul_ps(h, z.hPickup));
            lateral = _mm_add_ps(lateral, _mm_sub_ps(_mm_mul_ps(tv, z.side), _mm_mul_ps(hv, z.hPickup)));
        }
        float separate = 0;
        if (bPickup != 0) {
            float velocity = bv;
            if constexpr (impact)
                velocity += _mm_cvtss_f32(force) * g[0].impulse.m128_f32[0];
            float h = bc * bx + bs * velocity;
            bv = (bc * velocity - bs * bx) * (1 - damper);
            bx = h * (1 - damper);
            separate = h * bPickup;
        }
        across = sum(lateral) - bPickup * bv;
        if constexpr (impact) {
            compression = xh - sum(y) - bShape * bx;
        }
        return sum(out) + separate;
    }
    template <int S> void run(float *l, float *r, int frames, float pedal) {
        float target = (held || latched || alwaysOpen) ? 0.f : dampRate * (1 - pedal) * (1 - pedal);
        for (int i = 0; i < frames; ++i) {
            pedalLoss += (target - pedalLoss) * (180 * dt);
            if (blend > 0) {
                transmission = --blend ? transmission + ramp : targetTransmission;
                updateTransmission();
            }
            float a = contact ? step<S, true>(pedalLoss) : step<S, false>(pedalLoss);
            l[i] += a * (1 - pan) + across;
            r[i] += a * (1 + pan) - across;
            quiet = std::abs(a) + std::abs(across) < .0000005f ? quiet + dt : 0;
            if (--life <= 0 || quiet > .12f)
                break;
        }
        if (life <= 0 || quiet > .12f) {
            bx = bv = 0;
            for (int i = 0; i < count; ++i) {
                g[i].hx = g[i].hv = _mm_setzero_ps();
                for (int j = 0; j < S; ++j)
                    g[i].x[j] = g[i].v[j] = _mm_setzero_ps();
            }
            life = 0;
        }
    }
};
// A damped rotation driven by a bridge impulse.
struct Pole {
    float x{}, v{}, s{}, c{}, weight{};
    void tune(float f, float loss, float w, float dt) {
        float r = std::exp(-loss * dt);
        c = r * std::cos(2 * pi * f * dt);
        s = r * std::sin(2 * pi * f * dt);
        weight = w * dt;
    }
    float run(float input, float damp = 1) {
        float p = v + input * weight;
        v = (c * p - s * x) * damp;
        x = (s * p + c * x) * damp;
        return v;
    }
};
// The frame and undamped lengths ring after the short key-bed impulse.
// Four resonances share an update, with spatial weights at the two pickups.
struct Frame {
    V x{}, v{}, c{}, s{}, side{}, level{};
    void tune(int i, float f, float dt) {
        float loss = f < 1200 ? 5.45f + .017f * f : 2.7f + .00035f * f;
        float a = std::exp(-dt * loss);
        c.m128_f32[i] = a * std::cos(2 * pi * f * dt);
        s.m128_f32[i] = a * std::sin(2 * pi * f * dt);
        side.m128_f32[i] = .73f * std::sin(.021f * f);
        level.m128_f32[i] = 1 / std::sqrt(1 + f * f / 270000.f);
    }
    V next() {
        V q = _mm_add_ps(_mm_mul_ps(c, x), _mm_mul_ps(s, v));
        v = _mm_sub_ps(_mm_mul_ps(c, v), _mm_mul_ps(s, x));
        x = q;
        return _mm_mul_ps(v, level);
    }
};
struct Delay {
    std::vector<float> data;
    size_t pos = 0;
    float low = 0, alpha = .58f;
    void reset() {
        pos = 0;
        low = 0;
        std::fill(data.begin(), data.end(), 0.f);
    }
    float read() {
        low += alpha * (data[pos] - low);
        return low;
    }
    void write(float a) {
        data[pos] = a;
        if (++pos == data.size())
            pos = 0;
    }
    float scatter(float x, float k) {
        float y = data[pos] - k * x;
        write(x + k * y);
        return y;
    }
};
struct Room {
    std::array<Delay, 8> paths;
    explicit Room(float rate) {
        int i = 0;
        for (auto &d : paths)
            d.alpha = 1 - std::pow(1 - .58f, 48000.f / rate);
        for (float ms : {17.11f, 21.39f, 26.71f, 32.03f, 37.39f, 41.77f, 47.63f, 53.11f})
            paths[i++].data.resize(size_t(rate * .001f * ms));
    }
    void process(float &l, float &r, float send) {
        float a[8], sumAll = 0;
        for (int i = 0; i < 8; ++i) {
            a[i] = paths[i].read();
            sumAll += a[i];
        }
        for (int i = 0; i < 8; ++i)
            paths[i].write(((i & 1) ? r : l) * ((i & 2) ? 1.f : -1.f) + .753f * (.25f * sumAll - a[i]));
        l += send * .086f * (a[0] + a[3] - a[5] + a[6]);
        r += send * .086f * (a[1] - a[2] + a[4] + a[7]);
    }
};
float bounded(float v, float lo, float hi) {
    return std::isfinite(v) ? std::clamp(v, lo, hi) : 1.f;
}
float limit(float a) {
    float x = std::abs(a);
    return x < .68f ? a : std::copysign(.68f + .31f * (x - .68f) / (.31f + x - .68f), a);
}
} // namespace
struct Piano::Model {
    std::array<Key, 88> keys{};
    std::array<std::array<Pole, 3>, 88> sympathetic{};
    std::array<Pole, 36> board{};
    std::array<Pole, 12> actionModes{};
    std::array<Frame, 8> frame{};
    std::array<Delay, 3> diffuse{};
    std::array<Delay, 4> flexure{};
    Room room;
    float dt, pedal{}, soft{}, sost{}, noise{}, knock{}, lp{}, slow{}, dcL{}, dcR{},
        gain = 1, returnLevel = 1, symLevel = 1;
    float noiseScale, pedalImpulse{}, pedalBody{}, felt{}, keybed{};
    unsigned rng = 12345;
    Params params;
    explicit Model(int rate) : room(float(rate)), dt(1.f / rate) {
        diffuse[0].data.resize(size_t(.00289f * rate));
        diffuse[1].data.resize(size_t(.00477f * rate));
        diffuse[2].data.resize(size_t(.00619f * rate));
        flexure[0].data.resize(size_t(.00131f * rate));
        flexure[1].data.resize(size_t(.00273f * rate));
        flexure[2].data.resize(flexure[0].data.size());
        flexure[3].data.resize(flexure[1].data.size());
        noiseScale = std::sqrt(rate / 48000.f);
        for (int i = 0; i < 88; ++i) {
            int k = i + 21;
            keys[i].init(k, float(rate));
            for (int n = 1; n <= 3; ++n) {
                float f = partial(fundamental(k), stiffness(k), n);
                sympathetic[i][n - 1].tune(f, .95f + f * .001f, .87f / n, dt);
            }
        }
        // Short-lived flexure of the action rail / key bed. The broadband
        // impact drives this second path even for a very short treble string.
        int j = 0;
        for (float f :
             {113.f, 155.f, 197.f, 242.f, 295.f, 374.f, 441.f, 517.f, 629.f, 758.f, 916.f, 1194.f}) {
            actionModes[j++].tune(f, 42 + .027f * f, 1, dt);
        }
        constexpr float modes[] = {53,   82,   107,  126,  155,  180,  212,  247,  268,  298,  324,  371,
                                   409,  458,  496,  527,  603,  662,  703,  797,  887,  960,  1030, 1171,
                                   1285, 1437, 1577, 1799, 1970, 2230, 2651, 3057, 3571, 4205, 5320, 6411};
        for (int i = 0; i < 36; ++i) {
            float f = modes[i];
            board[i].tune(f, 9 + (.098f + .080f * unit((f - 450) / 450)) * f, 9 + .12f * f, dt);
        }
        constexpr float frameHz[] = {84,  109, 137,  155,  171,  196,  206,  225,  246,  267, 296,
                                     315, 343, 368,  397,  437,  484,  521,  576,  615,  658, 734,
                                     841, 957, 1327, 1489, 1578, 1678, 1778, 2111, 2457, 3041};
        for (int i = 0; i < 32; ++i)
            frame[i / 4].tune(i % 4, frameHz[i], dt);
    }
    void reset() {
        for (auto &key : keys)
            key.reset();
        for (auto &p : board)
            p.x = p.v = 0;
        for (auto &p : actionModes)
            p.x = p.v = 0;
        for (auto &p : frame)
            p.x = p.v = _mm_setzero_ps();
        for (auto &bank : sympathetic)
            for (auto &p : bank)
                p.x = p.v = 0;
        for (auto &d : room.paths)
            d.reset();
        pedal = soft = sost = noise = knock = lp = slow = dcL = dcR = 0;
        pedalImpulse = pedalBody = felt = keybed = 0;
        for (auto &d : diffuse)
            d.reset();
        for (auto &d : flexure)
            d.reset();
        rng = 12345;
        gain = params.gain;
        returnLevel = params.room;
        symLevel = params.resonance;
    }
    void block(float *out, int n) {
        float l[quantum]{}, r[quantum]{}, sym[quantum]{};
        for (auto &key : keys)
            if (key.life > 0) {
                switch (key.strings) {
                case 1:
                    key.run<1>(l, r, n, pedal);
                    break;
                case 2:
                    key.run<2>(l, r, n, pedal);
                    break;
                default:
                    key.run<3>(l, r, n, pedal);
                    break;
                }
            }
        // A one-way projection onto the first three modes of the passive strings.
        // The drop in Q at damper contact is continuous for partial pedal positions.
        for (int k = 0; k < 88; ++k) {
            auto &key = keys[k];
            float raised = key.held || key.latched || key.alwaysOpen ? 1.f : pedal;
            auto &bank = sympathetic[k];
            if (raised == 0 && std::abs(bank[0].v) + std::abs(bank[0].x) + std::abs(bank[1].v) +
                                       std::abs(bank[1].x) + std::abs(bank[2].v) + std::abs(bank[2].x) <
                                   1.e-9f)
                continue;
            float damp = 1 - (1 - raised) * 48 * dt;
            for (int i = 0; i < n; ++i) {
                float f = raised * .5f * (l[i] + r[i]);
                for (auto &p : bank)
                    sym[i] += p.run(f, damp);
            }
        }
        for (int i = 0; i < n; ++i) {
            rng = 1664525 * rng + 1013904223;
            float white = noiseScale * ((int(rng >> 8) - 8388608) / 8388608.f);
            lp += dt * 10000 * (white - lp);
            slow += dt * 1840 * (white - slow);
            float rail = 0;
            for (auto &p : actionModes)
                rail += p.run(0);
            // The pedal train reaches the frame more slowly than a hammer.
            pedalBody += dt * 325 * (pedalImpulse - pedalBody);
            pedalImpulse *= 1 - 43 * dt;
            felt += dt * 10000 * (lp - felt);
            keybed += dt * 10000 * (slow - keybed);
            float action =
                .2f * mix(lp, felt, .9f) * noise + mix(slow, keybed, .9f) * (knock + pedalBody) + rail;
            noise *= 1 - 190 * dt;
            knock *= 1 - 54 * dt;
            float bridge = .5f * (l[i] + r[i]);
            float direct = flexure[1].scatter(flexure[0].scatter(bridge, .57f), -.66f);
            float input = direct + action;
            float body = 0, side = 0;
            for (int j = 0; j < 36; ++j) {
                float p = board[j].run(input);
                body += p;
                side += j % 2 ? p : -p;
            }
            symLevel += dt * 240 * (params.resonance - symLevel);
            returnLevel += dt * 240 * (params.room - returnLevel);
            float bodyOut = .56f * body + action + symLevel * .32f * sym[i];
            V box = _mm_setzero_ps(), boxSide = box;
            for (auto &p : frame) {
                V a = p.next();
                box = _mm_add_ps(box, a);
                boxSide = _mm_add_ps(boxSide, _mm_mul_ps(a, p.side));
            }
            float mid = direct + bodyOut + sum(box);
            float field = diffuse[2].scatter(diffuse[1].scatter(diffuse[0].scatter(mid, .21f), -.58f), .65f);
            float lateral = flexure[3].scatter(flexure[2].scatter(.5f * (l[i] - r[i]), .57f), -.66f);
            float width = lateral + .16f * side + .254f * field + sum(boxSide);
            float left = .94f * mid + width, right = .94f * mid - width;
            dcL += dt * 175 * (left - dcL);
            dcR += dt * 175 * (right - dcR);
            left -= dcL;
            right -= dcR;
            room.process(left, right, returnLevel);
            gain += dt * 240 * (params.gain - gain);
            *out++ = limit(left * gain);
            *out++ = limit(right * gain);
        }
    }
};
Piano::Piano(int rate) {
    if (rate < 44100 || rate > 96000)
        throw std::invalid_argument("Unsupported sample rate");
    m = std::make_unique<Model>(rate);
}
Piano::~Piano() = default;
void Piano::reset() {
    m->reset();
}
void Piano::setParams(const Params &p) {
    m->params = {bounded(p.gain, 0, 2), bounded(p.brightness, .5f, 1.5f), bounded(p.resonance, 0, 2),
                 bounded(p.room, 0, 2)};
}
void Piano::noteOn(int k, int v) {
    if (k < 21 || k > 108)
        return;
    if (v <= 0) {
        noteOff(k);
        return;
    }
    float speed = m->keys[k - 21].strike(std::min(127, v), m->soft, m->params.brightness);
    const float kick = curve(k, {.0002f, .00028f, .00053f, .00158f, .0021f, .0041f, .0062f, .0115f, .015f}) *
                       std::pow(speed, .82f - .085f * unit((k - 94.f) / 14.f));
    int i = 0;
    for (auto &p : m->actionModes) {
        float direction = std::sin((.1f + .8f * (k - 21.f) / 87.f) * pi * (i + 1));
        p.v += kick * direction;
        ++i;
    }
    float flex = curve(k, {.00013f, .00027f, .00038f, .00047f, .0006f, .00088f, .00138f, .00261f, .00284f}) *
                 std::pow(speed, .8f - .30f * unit((k - 93.f) / 10.f));
    float tail =
        curve(k, {.00024f, .00039f, .000255f, .00021f, .00020f, .00041f, .00255f, .00392f, .00408f}) *
        std::pow(speed, 1.13f - .35f * unit((k - 78.f) / 15.f));
    for (int j = 0; j < 32; ++j) {
        float at = (.09f + .82f * (k - 21.f) / 87.f) * pi;
        float direction = std::sin(at * (j + 1) + .97f * j * j);
        m->frame[j / 4].x.m128_f32[j % 4] += direction * (j < 24 ? flex : tail);
    }
    m->noise = std::min(.08f, m->noise + .0032f * speed * (1.f + 1.25f * unit((speed - 2.f) / 2.5f)));
    m->knock = std::min(.08f, m->knock + .0039f * speed);
}
void Piano::noteOff(int k) {
    if (k < 21 || k > 108)
        return;
    if (m->keys[k - 21].held)
        m->knock = std::min(.08f, m->knock + .002f);
    m->keys[k - 21].held = false;
}
void Piano::control(int cc, int value) {
    float u = unit(value / 127.f);
    if (cc == 64) {
        float strength = u > m->pedal ? .0045f : .0060f;
        m->pedalImpulse = std::min(.014f, m->pedalImpulse + strength * std::abs(u - m->pedal));
        m->pedal = u;
    }
    if (cc == 66) {
        if ((u >= .5f) != (m->sost >= .5f))
            for (auto &key : m->keys)
                key.latched = u >= .5f && key.held;
        m->sost = u;
    }
    if (cc == 67)
        m->soft = u;
    if (cc == 123)
        for (auto &key : m->keys)
            key.held = false;
    if (cc == 120)
        m->reset();
    if (cc == 121) {
        control(64, 0);
        control(66, 0);
        control(67, 0);
    }
}
void Piano::render(float *out, int frames) {
    unsigned csr = _mm_getcsr();
    _mm_setcsr(csr | 0x8040u); // flush denormals locally
    while (frames > 0) {
        int n = std::min(frames, quantum);
        m->block(out, n);
        out += n * 2;
        frames -= n;
    }
    _mm_setcsr(csr);
}
} // namespace piano
