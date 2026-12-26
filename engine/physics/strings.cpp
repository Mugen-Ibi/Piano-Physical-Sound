#include "physics/strings.h"
#include "platform/simd.h"

namespace piano::physics {
namespace {
constexpr int firstTrichord = 41;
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
inline V divide(V x, V y) {
    return _mm256_div_ps(x, y);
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
inline V divide(V x, V y) {
    return _mm_div_ps(x, y);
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
inline float sum(V v) {
    __m128 x = v;
    x = _mm_add_ps(x, _mm_movehl_ps(x, x));
    return _mm_cvtss_f32(_mm_add_ss(x, _mm_shuffle_ps(x, x, 1)));
}
#endif
// The hammer feeds its result back to the strings. Accumulate its
// projections in eight fixed partial groups even on the four-lane path,
// to keep the contact calculation consistent across repeated strikes.
struct ContactSum {
    V low{}, high{};
    void accumulate(int group, V first, V second) {
        if (lanes == 4 && (group & 1))
            high = add(add(high, first), second);
        else
            low = add(add(low, first), second);
    }
};
inline float sum(const ContactSum &x) {
    if constexpr (lanes == 4)
        return sum(add(x.low, x.high));
    else
        return sum(x.low);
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
// Adjacent partials per lane group. Coordinates are [omega*q, q'] (m/s).
struct Group {
    V x[3], v[3], hx, hv;
    V c[3], s[3], hc, hs;
    V commonLoss, pickup, hPickup, side, felt;
    V impulse, shape, hProjection;
    V contactBand, basePickup, baseSide, baseHPickup, bridgeRatio;
    V tint, startTint, residual;
    V pulseX, pulseV;
};

// One-way axial response. Retain the sum frequencies of the geometric
// strain and project onto up to three longitudinal modes.
struct Axial {
    static constexpr int size = 40;
    alignas(32) float x[size + 8]{}, v[size + 8]{};
    V normal[size / lanes]{}, lateral[size / lanes]{};
    __m128 c{}, s{}, gain{}, q{}, speed{};
    int groups{};
    bool firstOnly{};
    float direct{}, scale{}, a1{}, a2{}, b0{}, z1{}, z2{};

    void init(int k, float f, float b, float length, float tension, int strings, float trim, float dt) {
        if (k >= 78)
            return;
        float ratio = curve(k, {17.1f, 15.7f, 13.9f, 13.2f, 13.f, 13.f, 13.f, 13.f, 13.f});
        // The second axial mode lies close to f13 + f15 in the low
        // bass. Relax this constraint across the winding transition.
        const float wound = 1 - ease((k - 31.f) / 10.f);
        ratio = mix(ratio, 14.08f, wound);
        // In the middle register the strongest interleaved lines cluster
        // around f6 + f7 and f7 + f8, either side of the first axial mode.
        const float mid = ease((k - 47.f) / 8.f);
        firstOnly = mid == 1;
        ratio = mix(ratio, 13.7f, mid);
        direct = 1 - .52f * mid;
        float cT = 2 * f * length;
        float ea = tension * ratio * ratio;
        scale = .041f * trim * ea / (8 * cT * cT) * strings * unit((60.f - k) / 6.f) *
                curve(k, {1.31f, 1.64f, 1.04f, .29f, 0.f, 0.f, 0.f, 0.f, 0.f});
        scale += .835f * trim * ea / (8 * cT * cT) * strings * mid * (1 - ease((k - 66.f) / 12.f));
        // Band of higher mobility under a force along the string.
        float center = 2 * pi * mix(1640.f, 3800.f, mid) * dt;
        float alpha = std::sin(center) / 3.4f;
        b0 = alpha / (1 + alpha);
        a1 = -2 * std::cos(center) / (1 + alpha);
        a2 = (1 - alpha) / (1 + alpha);
        for (int i = 0; i < size; ++i) {
            float fn = partial(f, b, i + 1);
            if (fn > 5200.f)
                break;
            // Smooth bridge response, also suppressing the low-order pairs.
            float a = fn / mix(435.f, 1500.f, mid);
            simd::set(normal[i / lanes], i % lanes, a * a / (1 + a * a) / std::sqrt(1 + b * (i + 1) * (i + 1)) / strings);
            groups = i / lanes + 1;
        }
        for (int j = 1; j <= 3; ++j) {
            float hz = f * ratio * j * (1 + .014f * std::sin(1.5f * j + .29f * k) * (1 - wound));
            if (hz > 11000.f || (j > 1 && firstOnly))
                continue;
            float angle = 2 * pi * hz * dt;
            float r = std::exp(-(44.f + .014f * hz) * dt * mix(1.f, .56f, wound));
            simd::set(s, j, r * std::sin(angle));
            simd::set(c, j, r * std::cos(angle));
            simd::set(gain, j, (j % 2 ? -1.f : 1.f) * angle / (1 + hz / 3300.f));
            if (j > 1)
                simd::scale(gain, j, 1 - mid);
            simd::scale(gain, j, 1 + .6f * (1 - ease((k - 26.f) / 5.f)));
        }
    }
    void project(int n, int strings, float share) {
        if (n > groups * lanes)
            return;
        // The normal coordinates are summed across wires, the slower
        // tangential coordinate is already shared. Project both onto a
        // single effective direction before forming quadratic products.
        int i = (n - 1) / lanes, j = (n - 1) % lanes;
        const float weight = simd::get(normal[i], j);
        simd::set(lateral[i], j, weight * strings * share);
        simd::set(normal[i], j, weight * (1 - share));
    }
    void strike(int k, float vh) {
        if (k >= 44)
            return;
        // Approximate the initial strain impulse missing from the truncated
        // modal sum. The same three modes then follow the transverse motion.
        const float impulse = 3.84f * (1 + .79f * (1 - ease((k - 23.f) / 7.f))) *
                              std::pow(.25f * vh, 1.8f) * (1 - ease((k - 35.f) / 9.f));
        speed = _mm_add_ps(speed, _mm_mul_ps(_mm_set1_ps(impulse), _mm_setr_ps(0, .45f, -1.f, .42f)));
    }
    void clear() {
        q = speed = _mm_setzero_ps();
        z1 = z2 = 0;
    }
    static inline V load(const float *src) {
#ifdef ATELIER_WIDE
        return _mm256_loadu_ps(src);
#else
        return _mm_loadu_ps(src);
#endif
    }
    static inline void store(float *dst, V value) {
#ifdef ATELIER_WIDE
        _mm256_store_ps(dst, value);
#else
        _mm_store_ps(dst, value);
#endif
    }
    template <int S> void capture(int i, V tx, V tv, V h, V hv) {
        V u = mul(tx, normal[i]), w = mul(tv, normal[i]);
        if constexpr (S == 3) {
            u = add(u, mul(h, lateral[i]));
            w = add(w, mul(hv, lateral[i]));
        }
        store(x + i * lanes, u);
        store(v + i * lanes, w);
    }
    template <bool single> ATELIER_FORCE_INLINE float run() {
        V a = zero(), b = a, d = a, e = a;
        for (int i = 0; i < groups * lanes; i += lanes) {
            V u = load(x + i), w = load(v + i);
            a = add(a, sub(mul(u, u), mul(w, w)));
            b = add(b, sub(mul(u, load(x + i + 1)), mul(w, load(v + i + 1))));
            if constexpr (!single) {
                d = add(d, sub(mul(u, load(x + i + 2)), mul(w, load(v + i + 2))));
                e = add(e, sub(mul(u, load(x + i + 3)), mul(w, load(v + i + 3))));
            }
        }
        __m128 force = _mm_setr_ps(0, sum(b), sum(d), sum(e));
        __m128 vel = _mm_add_ps(speed, _mm_mul_ps(force, gain));
        speed = _mm_sub_ps(_mm_mul_ps(vel, c), _mm_mul_ps(q, s));
        q = _mm_add_ps(_mm_mul_ps(q, c), _mm_mul_ps(vel, s));
        float forceOut = scale * (direct * sum(a) + simd::get(q, 1) + simd::get(q, 2) + simd::get(q, 3));
        float sample = b0 * forceOut + z1;
        z1 = z2 - a1 * sample;
        z2 = -b0 * forceOut - a2 * sample;
        return sample;
    }
};

// Fit hammer speed per key. Piecewise cubic interpolation in log speed
// gives the lightest touches useful resolution. Precompute once.
std::array<float, 128> hammerSpeeds(int key) {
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

struct Key {
    Axial axial;
    float pendingAxial{};
    std::array<float, 128> speeds{};
    std::array<Group, 96 / lanes> g{};
    int count{}, strings{}, midi{};
    float periodRatio{};
    float dt{}, mass{}, hardness{}, power{}, dtInvMass{}, pan{}, dampRate{}, treble{}, hysteresis{}, contactGain{};
    float transferUpper{};
    // Broad, short-lived response near the first transverse mode.
    float ax{}, av{}, ac{}, as{}, attackPickup{}, extraLoss{}, stretchGain{};
    // Inverse duration scale of the blow-dependent loss. Keep its
    // integrated small-signal decrement while changing the time scale.
    float lossScale{}, lossRetention{};
    float xh{}, vh{}, stiffnessN{}, compression{}, compliance{}, pedalLoss{}, quiet{}, across{};
    float bassShare{}, bridgeDrive{}, excursionScale{}, slideLoss{};
    float liftFromKey{}, fallStep{}, motion{}, normalCompliance[3]{}, contactWeight[3]{};
    float fullCompliance{}, projectionNorm{};
    // Second tangential unison component, resolved only on the fundamental.
    float bx{}, bv{}, bc{}, bs{}, bShape{}, bPickup{}, retreat{};
    int contact{}, life{};
    Damper *damperState{};
    void init(int k, float rate) {
        midi = k;
        speeds = hammerSpeeds(k);
        dt = 1 / rate;
        float f = fundamental(k), b = stiffness(k), t = (k - 21) / 87.f;
        strings = k < 29 ? 1 : k < firstTrichord ? 2 : 3;
        damperState->alwaysOpen = k >= firstUndamped;
        // The short treble wires approach the right side of the player.
        // Compensate for energy shared with the central frame and plate.
        pan = (t - .32f) * .41f + .19f * ease((k - 59.f) / 29.f);
        pan += .023f * ease((k - 68.f) / 20.f) - .074f * (1 - ease((k - 34.f) / 21.f));
        bassShare = 1 - ease((k - 35.f) / 16.f);
        // Empirical transmission of broadband hammer load across the
        // bridge transition and into the much shorter treble strings.
        contactGain = 1 - ease((k - 63.f) / 20.f);
        contactGain *= 1 - .52f * ease((k - 32.f) / 13.f) * (1 - ease((k - 53.f) / 10.f));
        treble = unit((k - 62.f) / 10.f);
        hysteresis = mix(.12f, .03f, treble);
        mass = mix(.012f, .0037f, t) * (1 - .6f * treble);
        // Smooth transition between the long unisons and the short treble.
        float middleRegister = ease((k - 55.f) / 6.f) * (1 - ease((k - 70.f) / 8.f));
        float bassK = curve(k, {57.f, 94.f, 172.f, 276.f, 490.f, 800.f, 1600.f, 3500.f, 5000.f});
        hardness = std::exp(mix(std::log(bassK), std::log(130.f * std::pow(f / 1000.f, 1.35f)), treble));
        hardness *= curve(k, {1.44f, 1.68f, 1.76f, 1.46f, 1.08f, 1.f, 1.f, 1.f, 1.f});
        power = mix(mix(2.35f, 3.05f, t), 1.24f, treble);
        // Rigid-target travel scale from the power-law spring's potential
        // at 1 m/s. Express the approximate contact time in string cycles.
        periodRatio = .0026f * f * std::pow(500 * (1 + power) * mass / hardness, 1 / (1 + power));
        float tension = curve(k, {780.f, 760.f, 710.f, 700.f, 690.f, 680.f, 660.f, 640.f, 630.f});
        float length = std::min(2.01f * std::exp(-.013f * (k - 21)), 390.f * std::pow(f, -.965f));
        // Fundamental fixes linear density at the chosen speaking length and tension.
        float modalMass = tension * (1 + b) / (8 * f * f * length);
        dtInvMass = dt / (strings * modalMass);
        compliance = dt * dt / mass;
        dampRate = damperLoss(k, dt);
        // Convert string excursion to relative felt clearance.
        float cushion = ease((k - 63.f) / 7.f);
        excursionScale = (200.f + 85.f * ease((k - 55.f) / 6.f) * (2 * cushion - 1)) / f;
        fallStep = damperStep(k, dt);
        float detune = curve(k, {.47f, 1.63f, 1.10f, 1.02f, 1.06f, .29f, .13f, .06f, .05f}) *
                       (1 + .09f * std::sin(1.73f * k));
        detune *= 1 - .15f * middleRegister;
        detune *= .68f + .32f * ease((k - 41.f) / 12.f);
        float point = .137f - .051f * t * t;
        // Keep the strike fraction just short of the eighth-mode node
        // through the change from wound pairs to plain-wire unisons.
        point -= .0047f * ease((k - 53.f) / 8.f) * (1 - ease((k - 71.f) / 12.f));
        if (k < 59)
            point = mix(.1226f, point, ease((k - 56.f) / 3.f));
        float trim = curve(k, {.146f, .183f, .186f, .225f, .265f, .23f, .21f, .163f, .14f});
        // Additional loss through the bridge for motion normal to the board.
        float normal = curve(k, {0.f, .18f, .34f, .63f, 2.35f, 3.26f, .39f, 1.64f, 3.12f});
        float pooled = curve(k, {.024f, .059f, .125f, .132f, .158f, .248f, .17f, .086f, .067f});
        trim *= curve(k, {.87f, .83f, .90f, .89f, 1.25f, 1.07f, .72f, .385f, .26f});
        if (k < 29)
            trim *= 1 + .4f * unit((k - 23.f) / 5.f);
        if (k >= 29 && k <= 40)
            trim *= 1 - .12f * unit((35.f - k) / 6.f) + .13f * unit((k - 36.f) / 4.f);
        // Regulation of the two bridge regions. Keep the high strings
        // present as the decay shortens. Use one trim at every dynamic.
        float voicing = curve(k, {1.3f, -.3f, -1.1f, -1.2f, .1f, 6.8f, 7.2f, 9.6f, 9.6f});
        if (k == 91 || k == 105)
            voicing -= k == 91 ? 1.35f : 1.1f;
        if (k == 92 || k == 104)
            voicing += 1.1f;
        voicing -= 1.15f * ease((k - 50.f) / 10.f) * (1 - ease((k - 65.f) / 6.f));
        const float tip = ease((k - 98.f) / 9.f);
        voicing += 3.4f * tip;
        voicing += 1.4f * (1 - ease((k - 21.f) / 6.f));
        trim *= std::exp2(voicing / 6.0206f);
        axial.init(k, f, b, length, tension, strings, trim, dt);
        // The transition from the lower treble to the last damped wires
        // changes both the unison beat period and the bridge response.
        const float slowBeat = ease((k - 70.f) / 4.f) * (1 - ease((k - 76.f) / 5.f));
        const float transition = ease((k - 76.f) / 4.f);
        const float lowerTreble = ease((k - 72.f) / 2.f) * (1 - transition);
        const float upperTreble = transition * (1 - ease((k - 82.f) / 7.f));
        const float shoulderKeys = ease((k - 72.f) / 7.f) * (1 - ease((k - 86.f) / 7.f));
        const float winding = 1 - ease((k - 38.f) / 9.f);
        // Static support reaction for a unit force at the strike point.
        float missing = point;
        const float longString = 1 - ease((k - 42.f) / 23.f);
        for (int n = 1; n <= 96; ++n) {
            float fn = partial(f, b, n);
            if (fn > std::min(.38f * rate, 16000.f))
                break;
            auto &z = g[(n - 1) / lanes];
            int i = (n - 1) % lanes;
            // Mean-square mode shape under a finite, Gaussian damper foot.
            // Partial nodes are less affected than antinodes.
            float span = pi * n * mix(.018f, .035f, t);
            float position = mix(.177f, .138f, t);
            float bearing = .5f - .5f * std::exp(-2 * span * span) * std::cos(2 * pi * n * position);
            simd::set(z.felt, i, .63f + .91f * bearing + .19f * unit(fn / 3500.f));
            count = (n + lanes - 1) / lanes;
            float width = (.004f + .004f * treble) / length;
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
            float shape = std::sin(pi * n * point) * std::exp(-.5f * std::pow(pi * width * n, 2.f));
            // Subtract a band-limited estimate of the resolved reaction.
            // Adjacent sine modes pull with opposite signs on the support.
            // Use the same finite felt profile as the contact.
            const float band = fn / 3200.f;
            const float reaction = (2.f * shape) / (pi * n * (1 + band * band));
            missing -= (n & 1) ? reaction : -reaction;
            float proj = shape / (2 * pi * fn * strings);
            // Reduce persistent motion just above the damper break. Use
            // the same fraction for contact compliance and radiation.
            if (n == 1)
                cross *= 1 - .42f * ease((k - 89.f) / 4.f) * (1 - ease((k - 96.f) / 4.f));
            simd::set(z.shape, i, proj * (1 - cross));
            simd::set(z.impulse, i, shape * dtInvMass);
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
            float shortString = unit((k - 68.f) / 12.f);
            float highMode = shortString * unit((n - 1.f) / 1.5f);
            float midrange = unit((k - 53.f) / 8.f) * unit((76.f - k) / 6.f);
            bridge += (.92f * midrange + .32f * shortString) / std::sqrt(float(n));
            // Coupled normal motion and the tangential aftersound have
            // different lifetimes, particularly above the damper break.
            float shortWire = ease((k - 70.f) / 11.f);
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
            simd::set(z.commonLoss, i, (1 - std::exp(-dt * bridge)) / strings);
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
            float slowRate = curve(k, {.23f, .21f, .29f, .402f, .76f, .96f, 1.23f, 1.05f, 1.03f});
            // Use a saturating frequency response for the extra tangential
            // loading of short wires. Lower partials retain a weakly damped
            // component, with the original loading recovered far above fc.
            const float ratio = fn / 3000.f;
            const float relief = shortWire / (1 + ratio * ratio);
            if (n == 1) {
                lossScale = 1 + 2.5f * relief;
                lossRetention = 1 - .78f * dt * lossScale;
            }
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
            float hr = std::exp(-dt * ((slowRate + .115f * waistLoss + .142f * centerLoss) *
                                           (1 - .12f * uppers - .20f * ring) +
                                       .00029f * (fn - f) * transfer));
            float hw = 2 * pi * (fn + split) * dt;
            simd::set(z.hc, i, hr * std::cos(hw));
            simd::set(z.hs, i, hr * std::sin(hw));
            if (fraction > 0) {
                float angle = hw - 2 * pi * separation * dt;
                // Give the smaller component a longer lifetime. This keeps
                // the early dip without losing both components at once.
                const float secondary = hr * std::exp(dt * .95f * upperTreble);
                bc = secondary * std::cos(angle);
                bs = secondary * std::sin(angle);
                bShape = proj * strings * cross * fraction;
                compliance += bs * simd::get(z.impulse, i) * bShape;
            }
            axial.project(n, strings, unit(2.4f * ease((k - 46.f) / 9.f) * cross));
            simd::set(z.hProjection, i, proj * strings * cross * (1 - fraction));
            compliance += simd::get(z.hs, i) * simd::get(z.impulse, i) * simd::get(z.hProjection, i);
            float r = std::exp(-dt * loss);
            for (int j = 0; j < strings; ++j) {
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
                float w = 2 * pi * fn * std::exp2(d / 1200.f) * dt;
                simd::set(z.c[j], i, r * std::cos(w));
                simd::set(z.s[j], i, r * std::sin(w));
                float contribution = simd::get(z.s[j], i) * simd::get(z.impulse, i) * simd::get(z.shape, i);
                normalCompliance[j] += contribution;
                compliance += contribution;
            }
            simd::set(z.contactBand, i, unit((fn - 400.f) / 1570.f) * unit((n - 1.f) / 1.4f));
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
            simd::set(z.pickup, i, trim * .041f * impedance * roll * radiation * ((n & 1) ? 1.f : -1.f) /
                                std::sqrt(1 + b * n * n));
            simd::scale(z.pickup, i, 1.f - .12f * shortString - .72f * unit((k - 79.f) / 12.f) *
                                             unit((fn - 4900.f) / 1500.f));
            // Bridge directivity in the upper register. The old, monotone
            // rolloff missed the shoulder below 6 kHz in both recordings.
            const float upper = ease((fn - 2370.f) / 2020.f) * (1 - ease((fn - 5320.f) / 1320.f));
            const float shoulder = (.46f + 1.08f * shortString) * upper * unit(n - 1.f);
            const float stop = .56f * ease((fn - 5560.f) / 1450.f) * (1 - shortString);
            simd::scale(z.pickup, i, 1 + shoulder - stop);
            // Empirical bridge transmission. Keep upper partials in the
            // attack while their energy decays faster than the fundamental.
            float presence = ease((fn - 1800.f) / 400.f) * (1 - ease((fn - 2700.f) / 720.f));
            simd::scale(z.pickup, i, 1 + .32f * presence * ease((n - 3.f) / 2.f) *
                                           ease((k - 39.f) / 8.f) * (1 - ease((k - 72.f) / 8.f)));
            float second = ease((k - 40.f) / 8.f) * (1 - ease((k - 56.f) / 6.f));
            float lower = ease((k - 48.f) / 8.f) * (1 - ease((k - 64.f) / 7.f));
            if (n == 2)
                simd::scale(z.pickup, i, 1 - .12f * second);
            if (n == 3 || n == 4)
                simd::scale(z.pickup, i, 1 - .22f * lower);
            if (k < 50) {
                // Broad residual mobility of the bass bridge, in octaves.
                auto bell = [fn](float freq, float spread) {
                    float d = std::log2(fn / freq) / spread;
                    return std::exp(-.5f * d * d);
                };
                float wound = 1 - ease((k - 41.f) / 9.f);
                float color = 3.8f * bell(102.f, .266f) - 2.4f * bell(320.f, .59f);
                simd::scale(z.pickup, i, std::exp2(wound * color / 6.0206f));
            }
            // Mix transferred and residual power before converting back
            // to pressure. The power fraction is an empirical estimate.
            simd::scale(z.pickup, i, std::sqrt(1 + .77f * (transfer - 1)));
            float pickup = simd::get(z.pickup, i);
            // The distributed plate replaces part of the local pickup. Undo
            // its smooth coloration and part of the upper-frequency rolloff
            // for this branch only. Both paths see the same moving felt.
            simd::set(z.bridgeRatio, i, (.62f + 2.50f * ease((fn - 480) / 1640)) *
                                     (1 - .48f * shortString) * (1 + 1.06f * upper * unit(n - 1.f)) /
                                     std::max(.85f, radiation));
            if (n == 1)
                simd::scale(z.bridgeRatio, i, 1 - .30f * ease((fn - 1950.f) / 1150.f));
            if (n == 1 && shortString > 0) {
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
            }
            simd::scale(z.pickup, i, 1 - cross);
            if (n == 1)
                bPickup = pickup * strings * cross * fraction;
            simd::set(z.hPickup, i, pickup * strings * cross * (1 - fraction));
            simd::set(z.side, i, pickup * (.42f + .16f * ease((k - 38.f) / 20.f) + .31f * ease((k - 62.f) / 21.f) +
                          .11f * std::cos(.011f * fn)) *
                std::cos(.49f * (n - 1)) * (1 - cross));
            simd::scale(z.side, i, 1 + .16f * ease((k - 76.f) / 5.f) * (1 - ease((k - 91.f) / 6.f)));
            simd::scale(z.side, i, 1 - .09f * (1 - ease((k - 38.f) / 9.f)));
            // Retain a common fundamental on the short wires while allowing
            // higher bass and midrange partials to radiate further off-axis.
            if (n == 1)
                simd::scale(z.side, i, 1 - .35f * ease((k - 74.f) / 13.f) * (1 - ease((k - 95.f) / 11.f)));
            simd::scale(z.side, i, 1 + .21f * ease((fn - 330.f) / 300.f) * (1 - ease((fn - 1390.f) / 650.f)) *
                                       (1 - ease((k - 67.f) / 14.f)));
            simd::set(z.basePickup, i, simd::get(z.pickup, i));
            simd::set(z.baseHPickup, i, simd::get(z.hPickup, i));
            simd::set(z.baseSide, i, simd::get(z.side, i));
        }
        transferUpper = missing * ease((k - 78.f) / 17.f);
        fullCompliance = compliance;
    }
    float targetTransmission{};
    bool tracking{};
    static V squaredAmplitude(V x, V v) {
        return add(mul(x, x), mul(v, v));
    }
    // The unknown common factor |phi| / omega cancels per partial.
    // The fundamental never changes colour, so omit the secondary F1.
    V energy(const Group &z) const {
        V n = squaredAmplitude(z.x[0], z.v[0]);
        for (int j = 1; j < strings; ++j)
            n = add(n, squaredAmplitude(z.x[j], z.v[j]));
        V normal = mul(clearMask(splat(-0.f), z.shape), n);
        V tangential = mul(clearMask(splat(-0.f), z.hProjection), squaredAmplitude(z.hx, z.hv));
        return add(normal, tangential);
    }
    static void transmit(Group &z, V tint) {
        z.tint = tint;
        V gain = add(splat(1), mul(z.tint, z.contactBand));
        z.pickup = mul(z.basePickup, gain);
        z.hPickup = mul(z.baseHPickup, gain);
        z.side = mul(z.baseSide, gain);
    }
    void reset() {
        for (auto &z : g) {
            z.hx = z.hv = zero();
            for (int j = 0; j < 3; ++j)
                z.x[j] = z.v[j] = zero();
        }
        axial.clear();
        contact = life = 0;
        pendingAxial = 0;
        tracking = false;
        ax = av = bx = bv = 0;
        quiet = pedalLoss = slideLoss = liftFromKey = motion = 0;
        damperState->held = damperState->latched = false;
    }
    float strike(float velocity, float soft, float brightness) {
        float u = velocity / 127.f;
        // At very low compression, keep some launch speed and reduce the
        // felt contrast between the worn groove and the adjacent surface.
        const float pressure = ease((velocity - 1.f) / 36.f);
        const int slot = int(velocity);
        float speed = mix(speeds[slot], speeds[std::min(slot + 1, 127)], velocity - slot);
        vh = speed * (1 - mix(.12f, .24f, pressure) * soft);
        pendingAxial = midi < 44 ? vh : 0;
        damperState->held = true;
        liftFromKey = damperLift(vh);
        // A grand's action shifts across the unison. Apply the same weights
        // in the impulse and the collocated displacement measurement.
        float shift = strings == 1 ? 0.f : ease((soft - .15f) / .85f);
        float norm = strings / (strings - shift);
        compliance = fullCompliance;
        projectionNorm = 0;
        for (int j = 0; j < strings; ++j) {
            float weight = norm * (j == 0 ? 1.f - shift : 1.f);
            contactWeight[j] = weight;
            projectionNorm += weight * weight;
            compliance += (weight * weight - 1) * normalCompliance[j];
        }
        ContactSum y;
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
        // A hammer still in flight cannot recolour a ringing wire.
        // Once a mixed state exists, keep resolving it for later blows
        // even if the nominal touch happens to repeat.
        tracking = life && (tracking || targetTransmission != next);
        targetTransmission = next;
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            if (tracking) {
                z.startTint = z.tint;
                z.residual = energy(z);
                z.pulseX = z.pulseV = zero();
            } else {
                transmit(z, splat(targetTransmission));
            }
        }
        for (int i = 0; i < count; ++i) {
            V q = mul(g[i].x[0], splat(contactWeight[0]));
            for (int j = 1; j < strings; ++j)
                q = add(q, mul(g[i].x[j], splat(contactWeight[j])));
            y.accumulate(i, mul(q, g[i].shape), mul(g[i].hx, g[i].hProjection));
        }
        xh = sum(y) + bShape * bx;
        retreat = 0;
        compression = 0;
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
        stiffnessN = hardness * std::pow(brightness, mix(3.f, .45f, treble)) * felt;
        // A receding bass string may outrun the hammer for nearly a cycle.
        // Allow delayed contacts. The excursion bound still retires a
        // retreating hammer as soon as no further impact is possible.
        contact = int((life ? .050f : .025f) / dt);
        // Empirical extra loss at large hammer speeds, relaxing after the blow.
        extraLoss = dt * unit((midi - 68.f) / 20.f) * (.03f + .84f * unit((vh - .65f) / 3.55f));
        extraLoss *= lossScale;
        life = int(25.f / dt);
        quiet = pedalLoss = slideLoss = 0;
        // The first non-zero force follows from the free-flight prediction.
        return vh;
    }
    // Once the hammer is in free flight the damped rotations and common
    // bridge loss cannot increase the modal two-norm. Cauchy-Schwarz gives
    // a conservative upper bound on every future contact-point excursion.
    template <int S> float reach() const {
        ContactSum total;
        V sign = splat(-0.f);
        auto square = [](V x) { return mul(x, x); };
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V e = zero();
            for (int j = 0; j < S; ++j)
                e = add(e, add(square(z.x[j]), square(z.v[j])));
            V a = root(mul(e, splat(projectionNorm)));
            V h = root(add(square(z.hx), square(z.hv)));
            total.accumulate(i, mul(a, clearMask(sign, z.shape)), mul(h, clearMask(sign, z.hProjection)));
        }
        return 1.e-7f + 1.001f * (sum(total) + std::abs(bShape) * std::sqrt(bx * bx + bv * bv));
    }
    // Eliminate the linear string modes before solving the unilateral contact.
    // For an impulse F*dt, next compression is freeCompression - compliance*F.
    template <int S> float hammer() {
        ContactSum projection;
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V q = zero();
            for (int j = 0; j < S; ++j)
                q = add(q, mul(splat(contactWeight[j]), add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j]))));
            V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
            projection.accumulate(i, mul(q, z.shape), mul(h, z.hProjection));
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
                // Rounding can put the correction on a bracket endpoint.
                // Never bisect away from that solution or a saturated load.
                if (candidate == force || hi == lo)
                    break;
                if (candidate >= hi && hi == 950.f)
                    force = hi;
                else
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
    template <int S, bool impact, bool open = false> ATELIER_FORCE_INLINE float step(float damper, float &load, float &upper) {
        const float push = impact ? hammer<S>() : 0.f;
        if constexpr (impact) {
            load += push * contactGain;
            upper += push * transferUpper;
            // This extra strain belongs to the impact. A weak bass hammer
            // may still be in flight while the previous note is ringing.
            if (push > 0 && pendingAxial > 0) {
                axial.strike(midi, pendingAxial);
                pendingAxial = 0;
            }
        }
        V force = splat(push);
        V out = zero(), lateral = out, drive = out;
        ContactSum y;
        V freeDecay = splat(1 - (damper - pedalLoss));
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            V tx = zero(), tv = tx;
            V nx[S], nv[S];
            V impulse = zero();
            if constexpr (impact)
                impulse = mul(force, z.impulse);
            if constexpr (impact) {
                // A single collocated response per partial suffices over
                // the short contact interval. Ignore unison detuning here.
                if (tracking) {
                    V v = add(z.pulseV, impulse);
                    V x = add(mul(z.hc, z.pulseX), mul(z.hs, v));
                    z.pulseV = sub(mul(z.hc, v), mul(z.hs, z.pulseX));
                    z.pulseX = x;
                    if (push > 0) {
                        // Sum the squared contact weights. Una corda
                        // redistributes the impulse unevenly across wires.
                        V basis = add(mul(splat(projectionNorm), z.shape), z.hProjection);
                        V e = mul(clearMask(splat(-0.f), basis), squaredAmplitude(x, z.pulseV));
                        V weight = divide(e, add(splat(1.e-28f), add(e, z.residual)));
                        transmit(z, add(z.startTint, mul(weight, sub(splat(targetTransmission), z.startTint))));
                    }
                }
            }
            for (int j = 0; j < S; ++j) {
                V x = z.x[j], v = z.v[j];
                if constexpr (impact)
                    v = add(v, mul(impulse, splat(contactWeight[j])));
                nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));
                tx = j == 0 ? nx[j] : add(tx, nx[j]);
                tv = j == 0 ? nv[j] : add(tv, nv[j]);
            }
            V leakX = mul(tx, z.commonLoss), leakV = mul(tv, z.commonLoss);
            V damp = open ? freeDecay : sub(freeDecay, mul(splat(pedalLoss), z.felt));
            for (int j = 0; j < S; ++j) {
                z.x[j] = open ? sub(nx[j], leakX) : mul(damp, sub(nx[j], leakX));
                z.v[j] = open ? sub(nv[j], leakV) : mul(damp, sub(nv[j], leakV));
            }
            V v = z.hv;
            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
            V slide = open ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            z.hv = open ? hv : mul(slide, hv);
            z.hx = open ? h : mul(slide, h);
            if constexpr (impact) {
                V projected = mul(nx[0], splat(contactWeight[0]));
                for (int j = 1; j < S; ++j)
                    projected = add(projected, mul(nx[j], splat(contactWeight[j])));
                y.accumulate(i, mul(projected, z.shape), mul(h, z.hProjection));
            }
            if (i < axial.groups)
                axial.capture<S>(i, tx, tv, h, hv);
            V forceAtBridge = add(mul(tx, z.pickup), mul(h, z.hPickup));
            out = add(out, forceAtBridge);
            drive = add(drive, mul(forceAtBridge, z.bridgeRatio));
            lateral = add(lateral, sub(mul(tv, z.side), mul(mul(hv, z.hPickup), splat(.75f))));
        }
        float separate = 0;
        if (bPickup != 0) {
            float velocity = bv;
            if constexpr (impact)
                velocity += simd::get(force, 0) * simd::get(g[0].impulse, 0);
            float h = bc * bx + bs * velocity;
            float slide = 1 - ((damper - pedalLoss) + slideLoss);
            bv = (bc * velocity - bs * bx) * slide;
            bx = h * slide;
            separate = h * bPickup;
        }
        across = sum(lateral) - bPickup * bv;
        if (attackPickup != 0) {
            float velocity = av;
            if constexpr (impact)
                velocity += simd::get(force, 0) * simd::get(g[0].impulse, 0);
            float h = ac * ax + as * velocity;
            av = ac * velocity - as * ax;
            ax = h;
            separate += attackPickup * ax;
            across += .38f * attackPickup * av;
        }
        if constexpr (impact) {
            compression = xh - sum(y) - bShape * bx;
        }
        if (axial.groups)
            separate += axial.firstOnly ? axial.run<true>() : axial.run<false>();
        if constexpr (S == 3) {
            // Re[(u+iv)^2] rejects DC and retains the sum frequencies
            // of the three wires, distinct from the stiff second partial.
            if (stretchGain > 0) {
                auto &z = g[0];
                float u = simd::get(z.x[0], 0) + simd::get(z.x[1], 0) + simd::get(z.x[2], 0);
                float v = simd::get(z.v[0], 0) + simd::get(z.v[1], 0) + simd::get(z.v[2], 0);
                separate += stretchGain * (u * u - v * v);
            }
        }
        bridgeDrive = sum(drive) + separate;
        return sum(out) + separate;
    }
    template <int S> void run(float *l, float *r, int frames, const float *lift, float *bass, float *longBridge,
                             BridgeField &field) {
        const bool supported = damperState->raised();
        const float position = 2 * bassShare - 1;
        for (int i = 0; i < frames; ++i) {
            // Key and rail independently support the damper. On release it
            // falls onto whichever support is higher. No reset on repedal.
            float gap = std::max(damperHeight(liftFromKey, fallStep, supported), lift[i]);
            float d = 1 - gap;
            // The smoothed modal coordinates are velocity-scaled. Convert
            // to relative excursion at the damper. At part pedal the felt
            // gradually loses contact as the vibration falls below its gap.
            float target = dampRate * d * d, tangential = target;
            if (gap > 0 && gap < 1) {
                float grazing = ease((motion * excursionScale - .5f * gap * gap * gap) * 3.f);
                float seated = seatedPressure(d);
                // A grazing damper arrests normal motion more efficiently
                // than lateral sliding. Both losses converge on full contact.
                target *= mix(seated, 1 + .45f * gap, grazing);
                tangential *= mix(seated, 1 - .68f * gap, grazing);
            }
            pedalLoss += (target - pedalLoss) * (320 * dt);
            slideLoss += (tangential - slideLoss) * (320 * dt);
            if (target == 0 && pedalLoss < 2.e-8f)
                pedalLoss = slideLoss = 0;
            float loss = pedalLoss + extraLoss;
            extraLoss = extraLoss < 3.e-8f ? 0.f : extraLoss * lossRetention;
            float a = contact ? step<S, true>(loss, field.contact[i], field.upper[i])
                              : (loss == 0 ? step<S, false, true>(0, field.contact[i], field.upper[i])
                                           : step<S, false>(loss, field.contact[i], field.upper[i]));
            float travel = std::abs(simd::get(g[0].x[S-1], 0)) + .5f * std::abs(simd::get(g[0].x[S-1], 1));
            motion += (travel - motion) * (90 * dt);
            l[i] += a * (1 - pan) + across;
            r[i] += a * (1 + pan) - across;
            bass[i] += bridgeDrive * bassShare;
            longBridge[i] += bridgeDrive * (1 - bassShare);
            // Project the motion at the source, before dispersion on the
            // path to the listener. No room or passive signal feeds back.
            const float load = .70f * a + .30f * bridgeDrive;
            field.common[i] += load;
            field.contrast[i] += position * load;
            field.local[midi - 21][i] = load;
            quiet = std::abs(a) + std::abs(across) < .0000005f ? quiet + dt : 0;
            if (--life <= 0 || quiet > .12f)
                break;
        }
        if (life <= 0 || quiet > .12f) {
            axial.clear();
            motion = 0;
            ax = av = bx = bv = 0;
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
    __m128 delay[8]{}, pole{};
    explicit Bank(int rate) {
        pole = _mm_set1_ps(std::exp(-2 * pi * 160.f / rate));
        for (int i = 0; i < 88; ++i) {
            keys[i].damperState = &dampers[i];
            keys[i].init(i + 21, float(rate));
        }
    }
    void reset() override {
        for (auto &k : keys)
            k.reset();
        for (auto &d : delay)
            d = _mm_setzero_ps();
    }
    void stopCourse(int key) override {
        keys[key].reset();
    }
    float strike(int key, float velocity, float soft, float brightness) override {
        return keys[key].strike(velocity, soft, brightness);
    }
    // First-order all-pass sections spread the low-frequency arrival
    // without changing steady-state gain or relative phase across paths.
    void disperse(float *l, float *r, int n, float *bass, float *longBridge) {
        for (int i = 0; i < n; ++i) {
            __m128 x = _mm_setr_ps(l[i], r[i], bass[i], longBridge[i]);
            for (auto &d : delay) {
                __m128 y = _mm_sub_ps(d, _mm_mul_ps(x, pole));
                d = _mm_add_ps(x, _mm_mul_ps(y, pole));
                x = y;
            }
            l[i] = simd::get(x, 0);
            r[i] = simd::get(x, 1);
            bass[i] = simd::get(x, 2);
            longBridge[i] = simd::get(x, 3);
        }
    }
    void block(float *l, float *r, int n, const float *lift, float *bass, float *longBridge) override {
        bridge.reset(n);
        for (auto &key : keys) {
            // At this point only single and double courses have accumulated.
            // Process the tail even when every bass key has gone quiet.
            if (key.midi == firstTrichord)
                disperse(l, r, n, bass, longBridge);
            if (key.life > 0) {
                switch (key.strings) {
                case 1:
                    key.run<1>(l, r, n, lift, bass, longBridge, bridge);
                    break;
                case 2:
                    key.run<2>(l, r, n, lift, bass, longBridge, bridge);
                    break;
                default:
                    key.run<3>(l, r, n, lift, bass, longBridge, bridge);
                    break;
                }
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
