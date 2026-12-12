#include "strings.h"
#include <immintrin.h>

namespace piano::physics {
namespace {
#ifdef ATELIER_WIDE
using V = __m256;
constexpr int lanes = 8;
inline V add(V x, V y) {
    return _mm256_add_ps(x, y);
}
inline V sub(V x, V y) {
    return _mm256_sub_ps(x, y);
}
inline V mul(V x, V y) {
    return _mm256_mul_ps(x, y);
}
inline V clearMask(V x, V y) {
    return _mm256_andnot_ps(x, y);
}
inline V root(V x) {
    return _mm256_sqrt_ps(x);
}
inline V zero() {
    return _mm256_setzero_ps();
}
inline V splat(float x) {
    return _mm256_set1_ps(x);
}
inline float &lane(V &v, int i) {
    return v.m256_f32[i];
}
inline float sum(V v) {
    __m128 x = _mm_add_ps(_mm256_castps256_ps128(v), _mm256_extractf128_ps(v, 1));
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
#else
using V = __m128;
constexpr int lanes = 4;
inline V add(V x, V y) {
    return _mm_add_ps(x, y);
}
inline V sub(V x, V y) {
    return _mm_sub_ps(x, y);
}
inline V mul(V x, V y) {
    return _mm_mul_ps(x, y);
}
inline V clearMask(V x, V y) {
    return _mm_andnot_ps(x, y);
}
inline V root(V x) {
    return _mm_sqrt_ps(x);
}
inline V zero() {
    return _mm_setzero_ps();
}
inline V splat(float x) {
    return _mm_set1_ps(x);
}
inline float &lane(V &v, int i) {
    return v.m128_f32[i];
}
inline float sum(V v) {
    __m128 x = v;
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
#endif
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
// Adjacent partials per lane group. Coordinates are [omega*q, q'] (m/s).
struct Group {
    V x[3], v[3], hx, hv;
    V c[3], s[3], hc, hs;
    V commonLoss, pickup, hPickup, side;
    V impulse, shape, hProjection;
    V contactBand, basePickup, baseSide, baseHPickup;
};

struct Key {
    std::array<Group, 96 / lanes> g{};
    int count{}, strings{}, midi{};
    float dt{}, mass{}, hardness{}, power{}, dtInvMass{}, pan{}, dampRate{}, treble{}, hysteresis{};
    float xh{}, vh{}, stiffnessN{}, compression{}, compliance{}, pedalLoss{}, quiet{}, across{};
    // Second tangential unison component, resolved only on the fundamental.
    float bx{}, bv{}, bc{}, bs{}, bShape{}, bPickup{}, retreat{};
    int contact{}, life{};
    Damper *damperState{};
    void init(int k, float rate) {
        midi = k;
        dt = 1 / rate;
        float f = fundamental(k), b = stiffness(k), t = (k - 21) / 87.f;
        strings = k < 29 ? 1 : k < 41 ? 2 : 3;
        damperState->alwaysOpen = k >= 89;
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
        float detune = curve(k, {.47f, 1.63f, 1.10f, 1.02f, 1.06f, .29f, .13f, .06f, .05f}) *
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
            auto &z = g[(n - 1) / lanes];
            int i = (n - 1) % lanes;
            count = (n + lanes - 1) / lanes;
            float width = (.004f + .004f * treble) / length;
            float first = n == 1 ? pooled : std::min(pooled, .152f);
            float cross = first + (.28f - first) * unit((fn - 950.f) / 1600.f) * unit((n - 1.f) / 6.f);
            // Higher-order bending motion is less efficiently coupled to the bridge.
            float uppers = unit((n - 1.f) / 4.f) * unit((k - 24.f) / 8.f) * unit((76.f - k) / 12.f);
            cross += .083f * uppers * unit((2400.f - fn) / 900.f);
            float ring = unit((k - 56.f) / 15.f) * unit((91.f - k) / 8.f) * unit((3600.f - fn) / 1450.f);
            if (n == 1 || n > 4)
                ring = 0;
            cross += .162f * ring;
            float shape = std::sin(pi * n * point) * std::exp(-.5f * std::pow(pi * width * n, 2.f));
            float proj = shape / (2 * pi * fn * strings);
            lane(z.shape, i) = proj * (1 - cross);
            lane(z.impulse, i) = shape * dtInvMass;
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
            if (strings == 1) {
                loss += .55f * bridge;
                bridge *= .45f;
            }
            lane(z.commonLoss, i) = (1 - std::exp(-dt * bridge)) / strings;
            // The less mobile polarization is shared by the strings of this
            // key. Its state is stored per string in strike-axis coordinates.
            float split = (.38f + .0014f * std::min(fn, 1200.f)) * (.86f + .35f * std::cos(.043f * fn));
            float fraction = n == 1 ? curve(k, {0.f, 0.f, 0.f, 0.f, .075f, .318f, .143f, .16f, .14f}) : 0;
            float separation = curve(k, {1.f, 1.f, 1.f, 1.f, 1.84f, 1.89f, 1.15f, 1.31f, 1.4f}) *
                               (1 + .046f * std::sin(k * 1.13f));
            if (n == 1) {
                float center = curve(k, {.2f, .26f, .37f, .51f, .75f, .56f, 1.78f, 1.62f, 1.62f});
                split = mix(split, center + fraction * separation, unit((k - 42.f) / 20.f));
            }
            float slowRate = curve(k, {.23f, .21f, .29f, .402f, .76f, .96f, 1.23f, 1.05f, 1.03f});
            float hr = std::exp(-dt * ((slowRate + .115f * waistLoss + .142f * centerLoss) *
                                           (1 - .12f * uppers - .20f * ring) +
                                       .00029f * (fn - f)));
            float hw = 2 * pi * (fn + split) * dt;
            lane(z.hc, i) = hr * std::cos(hw);
            lane(z.hs, i) = hr * std::sin(hw);
            if (fraction > 0) {
                float angle = hw - 2 * pi * separation * dt;
                bc = hr * std::cos(angle);
                bs = hr * std::sin(angle);
                bShape = proj * strings * cross * fraction;
                compliance += bs * lane(z.impulse, i) * bShape;
            }
            lane(z.hProjection, i) = proj * strings * cross * (1 - fraction);
            compliance += lane(z.hs, i) * lane(z.impulse, i) * lane(z.hProjection, i);
            float r = std::exp(-dt * loss);
            for (int j = 0; j < strings; ++j) {
                float d = (j - .5f * (strings - 1)) * detune * (j == 0 ? 1.09f : .94f);
                // Avoid a perfectly correlated notch sweeping through every overtone.
                // Upper modes share the bridge and exhibit smaller relative splits.
                float locking =
                    std::pow(float(n), -.60f * unit((k - 30.f) / 18.f) - .25f * unit((k - 64.f) / 8.f));
                if (n > 1)
                    d *= locking * (1 + .24f * std::sin(float(n * j + k + 3 * n)));
                float w = 2 * pi * fn * std::exp2(d / 1200.f) * dt;
                lane(z.c[j], i) = r * std::cos(w);
                lane(z.s[j], i) = r * std::sin(w);
                compliance += lane(z.s[j], i) * lane(z.impulse, i) * lane(z.shape, i);
            }
            lane(z.contactBand, i) = unit((fn - 400.f) / 1570.f) * unit((n - 1.f) / 1.4f);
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
            roll *= std::pow(float(n), -1.08f * unit((k - 66.f) / 13.f));
            if (n == 2)
                roll *= 1 + .70f * std::exp(-.5f * std::pow((k - 68.f) / 3.1f, 2.f));
            if (fn > 1700 && n > 1)
                roll *= 1 - .37f * unit((fn - 1700.f) / 800.f);
            lane(z.pickup, i) = trim * .041f * impedance * roll * radiation * ((n & 1) ? 1.f : -1.f) /
                                std::sqrt(1 + b * n * n);
            float pickup = lane(z.pickup, i);
            lane(z.pickup, i) *= 1 - cross;
            if (n == 1)
                bPickup = pickup * strings * cross * fraction;
            lane(z.hPickup, i) = pickup * strings * cross * (1 - fraction);
            lane(z.side, i) =
                pickup * (.45f + .12f * std::cos(.011f * fn)) * std::cos(.49f * (n - 1)) * (1 - cross);
            lane(z.basePickup, i) = lane(z.pickup, i);
            lane(z.baseHPickup, i) = lane(z.hPickup, i);
            lane(z.baseSide, i) = lane(z.side, i);
        }
    }
    float transmission{}, targetTransmission{}, ramp{};
    int blend{};
    void updateTransmission() {
        V scale = splat(transmission);
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V gain = add(splat(1), mul(scale, z.contactBand));
            z.pickup = mul(z.basePickup, gain);
            z.hPickup = mul(z.baseHPickup, gain);
            z.side = mul(z.baseSide, gain);
        }
    }
    void reset() {
        for (auto &z : g) {
            z.hx = z.hv = zero();
            for (int j = 0; j < 3; ++j)
                z.x[j] = z.v[j] = zero();
        }
        contact = life = 0;
        bx = bv = 0;
        quiet = pedalLoss = 0;
        damperState->held = damperState->latched = false;
    }
    float strike(int velocity, float soft, float brightness) {
        float u = velocity / 127.f;
        float touch = curve(midi, {1.98f, 2.01f, 2.11f, 2.14f, 2.35f, 2.43f, 2.68f, 2.57f, 2.49f});
        vh = (.085f + 5.7f * std::pow(u, touch)) * (1 - .24f * soft);
        damperState->held = true;
        V y = zero();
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
                q = add(q, g[i].x[j]);
            y = add(y, mul(q, g[i].shape));
            y = add(y, mul(g[i].hx, g[i].hProjection));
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
        V total = zero(), sign = splat(-0.f);
        auto square = [](V x) { return mul(x, x); };
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V e = zero();
            for (int j = 0; j < S; ++j)
                e = add(e, add(square(z.x[j]), square(z.v[j])));
            V a = root(mul(e, splat(float(S))));
            V h = root(add(square(z.hx), square(z.hv)));
            total = add(total, mul(a, clearMask(sign, z.shape)));
            total = add(total, mul(h, clearMask(sign, z.hProjection)));
        }
        return 1.e-7f + 1.001f * (sum(total) + std::abs(bShape) * std::sqrt(bx * bx + bv * bv));
    }
    // Eliminate the linear string modes before solving the unilateral contact.
    // For an impulse F*dt, next compression is freeCompression - compliance*F.
    template <int S> float hammer() {
        V projection = zero();
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V q = zero();
            for (int j = 0; j < S; ++j)
                q = add(q, add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j])));
            projection = add(projection, mul(q, z.shape));
            V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
            projection = add(projection, mul(h, z.hProjection));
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
    template <int S, bool impact, bool open = false> float step(float damper) {
        V force = splat(impact ? hammer<S>() : 0.f);
        V out = zero(), y = out, lateral = out;
        V damp = splat(1 - damper);
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V tx = zero(), tv = tx;
            V nx[S], nv[S];
            V impulse = zero();
            if constexpr (impact)
                impulse = mul(force, z.impulse);
            for (int j = 0; j < S; ++j) {
                V x = z.x[j], v = z.v[j];
                if constexpr (impact)
                    v = add(v, impulse);
                nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));
                tx = j == 0 ? nx[j] : add(tx, nx[j]);
                tv = j == 0 ? nv[j] : add(tv, nv[j]);
            }
            V leakX = mul(tx, z.commonLoss), leakV = mul(tv, z.commonLoss);
            for (int j = 0; j < S; ++j) {
                z.x[j] = open ? sub(nx[j], leakX) : mul(damp, sub(nx[j], leakX));
                z.v[j] = open ? sub(nv[j], leakV) : mul(damp, sub(nv[j], leakV));
            }
            V v = z.hv;
            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
            z.hv = open ? hv : mul(damp, hv);
            z.hx = open ? h : mul(damp, h);
            if constexpr (impact) {
                y = add(y, mul(tx, z.shape));
                y = add(y, mul(h, z.hProjection));
            }
            out = add(out, mul(tx, z.pickup));
            out = add(out, mul(h, z.hPickup));
            lateral = add(lateral, sub(mul(tv, z.side), mul(hv, z.hPickup)));
        }
        float separate = 0;
        if (bPickup != 0) {
            float velocity = bv;
            if constexpr (impact)
                velocity += lane(force, 0) * lane(g[0].impulse, 0);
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
        float target = damperState->raised() ? 0.f : dampRate * (1 - pedal) * (1 - pedal);
        for (int i = 0; i < frames; ++i) {
            pedalLoss += (target - pedalLoss) * (180 * dt);
            if (blend > 0) {
                transmission = --blend ? transmission + ramp : targetTransmission;
                updateTransmission();
            }
            float a = contact ? step<S, true>(pedalLoss)
                              : (pedalLoss == 0 ? step<S, false, true>(0) : step<S, false>(pedalLoss));
            l[i] += a * (1 - pan) + across;
            r[i] += a * (1 + pan) - across;
            quiet = std::abs(a) + std::abs(across) < .0000005f ? quiet + dt : 0;
            if (--life <= 0 || quiet > .12f)
                break;
        }
        if (life <= 0 || quiet > .12f) {
            bx = bv = 0;
            for (int i = 0; i < count; ++i) {
                g[i].hx = g[i].hv = zero();
                for (int j = 0; j < S; ++j)
                    g[i].x[j] = g[i].v[j] = zero();
            }
            life = 0;
        }
    }
};

struct Bank final : Strings {
    std::array<Key, 88> keys{};
    explicit Bank(int rate) {
        for (int i = 0; i < 88; ++i) {
            keys[i].damperState = &dampers[i];
            keys[i].init(i + 21, float(rate));
        }
    }
    void reset() override {
        for (auto &k : keys)
            k.reset();
    }
    float strike(int key, int velocity, float soft, float brightness) override {
        return keys[key].strike(velocity, soft, brightness);
    }
    void block(float *l, float *r, int n, float pedal) override {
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
    }
};
} // namespace
#ifdef ATELIER_WIDE
std::unique_ptr<Strings> makeAVX(int rate)
#else
std::unique_ptr<Strings> makeSSE(int rate)
#endif
{
    return std::make_unique<Bank>(rate);
}
} // namespace piano::physics
