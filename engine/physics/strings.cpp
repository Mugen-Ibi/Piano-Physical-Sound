#include "physics/strings.h"
#include "physics/axial.h"
#include "physics/modes.h"
#include "numerics/contact.h"
#ifdef ATELIER_WIDE
#include "numerics/contact4.h"
#endif
#include "parameters/coupling.h"
#include "parameters/felt.h"
#include "parameters/projection.h"
#include "parameters/touch.h"
#include <array>
#include <cmath>

namespace piano::physics {
// This file is compiled twice. Give the two concrete types distinct,
// path-independent MSVC runtime names. File-local probes still use Bank.
#if !defined(_MSC_VER)
namespace {
#elif defined(ATELIER_WIDE)
inline namespace string_bank_avx2 {
#else
inline namespace string_bank_sse2 {
#endif
// Complex, rotating coordinates like the string bank. The state follows
// the coherent part of the unison, including its decay and restrikes.
// It only affects radiation, never the collocated hammer observation.
struct LocalRadiation {
    V c{}, s{}, drive{}, share{}, x{}, v{};
    bool enabled{};

    void prepare(int lane, const LocalMode &mode) {
        simd::set(c, lane, mode.c);
        simd::set(s, lane, mode.s);
        simd::set(drive, lane, mode.drive);
        simd::set(share, lane, mode.fraction);
        enabled |= mode.fraction > 0;
    }
    void apply(V &tx, V &tv) {
        const V prev = x;
        x = add(mul(drive, tx), add(mul(c, prev), mul(s, v)));
        v = add(mul(drive, tv), sub(mul(c, v), mul(s, prev)));
        tx = add(tx, mul(share, sub(x, tx)));
        tv = add(tv, mul(share, sub(v, tv)));
    }
};

// Keep the samples out of the per-key streaming data. A new stroke resets
// just the counters, including when two note-ons arrive without a render.
struct ForceHistory {
    struct Totals {
        double sum{};
        float peak{};
        int loaded{}, count{};
        bool truncated{};
    } totals;
    int window{};
    decltype(HammerTrace::force) force{};

    void append(float value) noexcept {
        if (value > 0) {
            totals.sum += value;
            totals.peak = std::max(totals.peak, value);
            ++totals.loaded;
            if (totals.count == window)
                totals.truncated = true;
        }
        if (totals.loaded && totals.count < window)
            force[totals.count++] = value;
    }
};

// No per-sample dispatch. Key owns the full contact and modal state
// of one course. Only damper commands and bridge output cross courses.
struct Key {
    float pendingAxial{};
    int count{}, strings{}, midi{};
    HammerDesign felt{};
    float dt{}, dtInvMass{}, pan{}, dampRate{}, contactGain{};
    float transferUpper{};
    // Broad, short-lived response near the first transverse mode.
    Transient transient{};
    float ax{}, av{}, extraLoss{};
    // Inverse duration scale of the blow-dependent loss. Keep its
    // integrated small-signal decrement while changing the time scale.
    float lossScale{}, lossRetention{};
    float xh{}, vh{}, stiffnessN{}, compression{}, compliance{}, pedalLoss{}, quiet{}, across{};
    float bassShare{}, bridgeDrive{}, excursionScale{}, slideLoss{};
    float liftFromKey{}, fallStep{}, motion{}, normalCompliance[3]{}, contactWeight[3]{};
    float fullCompliance{}, projectionNorm{};
    // Second tangential unison component, resolved only on the fundamental.
    float bx{}, bv{}, bc{}, bs{}, bShape{}, bPickup{}, retreat{};
    int contact{}, life{}, impactDelay{-1};
    Damper *damperState{};
    ForceHistory *history{};
    float targetTransmission{};
    bool tracking{};
    std::uint8_t observedModes{}; // Resolved orders, excluding SIMD padding.
    // Scalar recurrence state precedes the modal bank. Keep the launch
    // table, read only at strike time, after the streaming data.
    Axial axial;
    LocalRadiation local;
    std::array<Group, 96 / lanes> g{};
    std::array<float, 128> speeds{};

    void init(int k, float rate) {
        const auto scale = scaleAt(k);
        const Regulation r(k);
        const float f = scale.f, b = scale.b, t = scale.t, point = scale.point;
        const float length = scale.length, tension = scale.tension;
        const float trim = r.trim;
        strings = scale.strings;
        felt = hammerDesign(k, t, f);
        midi = k;
        speeds = hammerSpeeds(k);
        dt = 1 / rate;
        damperState->alwaysOpen = k >= firstUndamped;
        pan = r.panPosition(t);
        contactGain = r.contactGain();
        bassShare = 1 - ease((k - 35.f) / 16.f);
        dtInvMass = dt / (strings * scale.modalMass());
        compliance = dt * dt / felt.mass;
        dampRate = damperLoss(k, dt);
        // Convert string excursion to relative felt clearance.
        float cushion = ease((k - 63.f) / 7.f);
        excursionScale = (200.f + 85.f * ease((k - 55.f) / 6.f) * (2 * cushion - 1)) / f;
        fallStep = damperStep(k, dt);
        axial.init(k, f, b, length, tension, strings, trim, dt);
        // Static support reaction for a unit force at the strike point.
        float missing = point;
        for (int n = 1; n <= 96; ++n) {
            float fn = partial(f, b, n);
            if (fn > std::min(.38f * rate, 16000.f))
                break;
            auto &z = g[(n - 1) / lanes];
            int i = (n - 1) % lanes;
            simd::set(z.felt, i, feltFootprint(t, fn, n));
            count = (n + lanes - 1) / lanes;
            const float width = (.004f + .004f * felt.treble) / length;
            const auto projection = partition(r, n, fn);
            const auto loss = lossRates(r, scale, projection, n, fn);
            if (n <= 4) {
                observedModes = static_cast<std::uint8_t>(n);
                local.prepare(n - 1, localMode(r, n, fn, loss.wire + loss.bridge, dt));
            }
            const auto [split, fraction, separation] = lateralPair(r, n, fn);
            const float cross = projection.beta;
            float shape = std::sin(pi * n * point) * std::exp(-.5f * std::pow(pi * width * n, 2.f));
            // Subtract a band-limited estimate of the resolved reaction.
            // Adjacent sine modes pull with opposite signs on the support.
            // Use the same finite felt profile as the contact.
            const float band = fn / 3200.f;
            const float reaction = (2.f * shape) / (pi * n * (1 + band * band));
            missing -= (n & 1) ? reaction : -reaction;
            float proj = shape / (2 * pi * fn * strings);
            simd::set(z.shape, i, proj * (1 - cross));
            simd::set(z.impulse, i, shape * dtInvMass);
            simd::set(z.commonLoss, i, (1 - std::exp(-dt * loss.bridge)) / strings);
            if (n == 1) {
                lossScale = 1 + 2.5f * loss.relief;
                lossRetention = 1 - .78f * dt * lossScale;
            }
            const float hr = std::exp(-dt * loss.lateral);
            float hw = 2 * pi * (fn + split) * dt;
            simd::set(z.hc, i, hr * std::cos(hw));
            simd::set(z.hs, i, hr * std::sin(hw));
            if (fraction > 0) {
                float angle = hw - 2 * pi * separation * dt;
                // Give the smaller component a longer lifetime. This keeps
                // the early dip without losing both components at once.
                const float secondary = hr * std::exp(dt * .95f * r.upperTreble);
                bc = secondary * std::cos(angle);
                bs = secondary * std::sin(angle);
                bShape = proj * strings * cross * fraction;
                compliance += bs * simd::get(z.impulse, i) * bShape;
            }
            axial.project(n, strings, unit(2.4f * ease((k - 46.f) / 9.f) * cross));
            simd::set(z.hProjection, i, proj * strings * cross * (1 - fraction));
            compliance += simd::get(z.hs, i) * simd::get(z.impulse, i) * simd::get(z.hProjection, i);
            const float decay = std::exp(-dt * loss.wire);
            for (int j = 0; j < strings; ++j) {
                const float d = r.offsetCents(j, n, fn, b, strings);
                float w = 2 * pi * fn * std::exp2(d / 1200.f) * dt;
                simd::set(z.c[j], i, decay * std::cos(w));
                simd::set(z.s[j], i, decay * std::sin(w));
                float contribution = simd::get(z.s[j], i) * simd::get(z.impulse, i) * simd::get(z.shape, i);
                normalCompliance[j] += contribution;
                compliance += contribution;
            }
            simd::set(z.contactBand, i, unit((fn - 400.f) / 1570.f) * unit((n - 1.f) / 1.4f));
            const auto [pickup, bridgeRatio, side] = projectPressure(scale, r, n, fn, cross, loss.transfer);
            if (n == 1) {
                transient = trebleResponse(r, fn, dt, strings, pickup);
                bPickup = pickup * strings * cross * fraction;
            }
            simd::set(z.bridgeRatio, i, bridgeRatio);
            simd::set(z.pickup, i, pickup * (1 - cross));
            simd::set(z.hPickup, i, pickup * strings * cross * (1 - fraction));
            simd::set(z.side, i, side);
            simd::set(z.basePickup, i, simd::get(z.pickup, i));
            simd::set(z.baseHPickup, i, simd::get(z.hPickup, i));
            simd::set(z.baseSide, i, simd::get(z.side, i));
        }
        transferUpper = missing * ease((k - 78.f) / 17.f);
        fullCompliance = compliance;
    }

    void reset() {
        for (auto &z : g) {
            z.hx = z.hv = zero();
            for (int j = 0; j < 3; ++j)
                z.x[j] = z.v[j] = zero();
        }
        axial.clear();
        local.x = local.v = zero();
        contact = life = 0;
        impactDelay = -1;
        history = nullptr;
        pendingAxial = 0;
        tracking = false;
        ax = av = bx = bv = 0;
        quiet = pedalLoss = slideLoss = liftFromKey = motion = 0;
        damperState->held = damperState->latched = false;
        damperState->finger = {};
        damperState->seat = {};
    }
    float strike(float velocity, float soft, float brightness) {
        const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, velocity, soft, pressure);
        pendingAxial = midi < 44 ? vh : 0;
        damperState->held = true;
        damperState->finger = {};
        damperState->seat.waiting = false;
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
        const auto [contactBrightness, next] = voicing(midi, velocity, brightness, soft, vh,
                                                        felt.power, felt.periodRatio);
        // A hammer still in flight cannot recolour a ringing wire.
        // Once a mixed state exists, keep resolving it for later blows
        // even if the nominal touch happens to repeat.
        tracking = life && (tracking || targetTransmission != next);
        targetTransmission = next;
        for (int i = 0; i < count; ++i) {
            Group &z = g[i];
            if (tracking) {
                z.startTint = z.tint;
                z.residual = energy(z, strings);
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
        stiffnessN = felt.stiffness(velocity, vh, contactBrightness, pressure, soft, midi);
        // A receding bass string may outrun the hammer for nearly a cycle.
        // Allow delayed contacts. The excursion bound still retires a
        // retreating hammer as soon as no further impact is possible.
        contact = int((life ? .050f : .025f) / dt);
        impactDelay = -1;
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
    template <int S, bool uniform>
#ifdef ATELIER_WIDE
    ATELIER_FORCE_INLINE
#endif
    float predict() {
        ContactSum projection;
        for (int i = 0; i < count; ++i) {
            const auto &z = g[i];
            V q = zero();
            for (int j = 0; j < S; ++j) {
                V predicted = add(mul(z.c[j], z.x[j]), mul(z.s[j], z.v[j]));
                q = add(q, uniform ? predicted : mul(splat(contactWeight[j]), predicted));
            }
            V h = add(mul(z.hc, z.hx), mul(z.hs, z.hv));
            projection.accumulate(i, mul(q, z.shape), mul(h, z.hProjection));
        }
        return xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;
    }
    template <int S, bool uniform> ATELIER_FORCE_INLINE float hammer() {
        const float freeCompression = predict<S, uniform>();
        const Contact input{freeCompression, compression, compliance, dt, stiffnessN, felt.power, felt.hysteresis};
        return solveContact(input);
    }
    template <int S> ATELIER_FORCE_INLINE void advanceHammer(float force) {
        vh -= dt * force / felt.mass;
        xh += vh * dt;
        if (force > 0) {
            // A tiny interval can fall entirely between screen refreshes.
            // Latch the actual first contact, including a delayed restrike.
            if (impactDelay < 0)
                impactDelay = int(25.f / dt) - life;
            retreat = 0;
        }
        if (--contact > 0 && vh < 0 && force == 0) {
            if (retreat == 0)
                retreat = reach<S>();
            if (xh < -retreat)
                contact = 0;
        }
        if (history)
            history->append(force);
    }
    // Extra amplitude loss from the hammer can outlast the contact even
    // with full damper clearance. It still affects both polarizations.
    enum class Loss { general, blowOnly, none };
    template <int S, bool impact, Loss loss = Loss::general, bool uniform = false>
    ATELIER_FORCE_INLINE float step(float damper, float &load, float &upper, float push = 0) {
        constexpr bool open = loss == Loss::none;
        constexpr bool lifted = loss != Loss::general;
        if constexpr (impact) {
            advanceHammer<S>(push);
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
                    v = add(v, uniform ? impulse : mul(impulse, splat(contactWeight[j])));
                nx[j] = add(mul(z.c[j], x), mul(z.s[j], v));
                nv[j] = sub(mul(z.c[j], v), mul(z.s[j], x));
                tx = j == 0 ? nx[j] : add(tx, nx[j]);
                tv = j == 0 ? nv[j] : add(tv, nv[j]);
            }
            V leakX = mul(tx, z.commonLoss), leakV = mul(tv, z.commonLoss);
            V damp = lifted ? freeDecay : sub(freeDecay, mul(splat(pedalLoss), z.felt));
            for (int j = 0; j < S; ++j) {
                z.x[j] = open ? sub(nx[j], leakX) : mul(damp, sub(nx[j], leakX));
                z.v[j] = open ? sub(nv[j], leakV) : mul(damp, sub(nv[j], leakV));
            }
            V v = z.hv;
            if constexpr (impact)
                v = add(v, impulse);
            V h = add(mul(z.hc, z.hx), mul(z.hs, v));
            V hv = sub(mul(z.hc, v), mul(z.hs, z.hx));
            V slide = lifted ? freeDecay : sub(freeDecay, mul(splat(slideLoss), z.felt));
            z.hv = open ? hv : mul(slide, hv);
            z.hx = open ? h : mul(slide, h);
            if constexpr (impact) {
                // The wire sum already has the contact projection's order.
                // Reuse it only when every strike weight is exactly one.
                V projected = tx;
                if constexpr (!uniform) {
                    projected = mul(nx[0], splat(contactWeight[0]));
                    for (int j = 1; j < S; ++j)
                        projected = add(projected, mul(nx[j], splat(contactWeight[j])));
                }
                y.accumulate(i, mul(projected, z.shape), mul(h, z.hProjection));
            }
            if (i < axial.groups)
                axial.capture<S>(i, tx, tv, h, hv);
            // The distributed plate has its own modal buildup.
            V forceAtBridge = add(mul(tx, z.pickup), mul(h, z.hPickup));
            drive = add(drive, mul(forceAtBridge, z.bridgeRatio));
            if constexpr (S == 3) {
                if (i == 0 && local.enabled) {
                    local.apply(tx, tv);
                    forceAtBridge = add(mul(tx, z.pickup), mul(h, z.hPickup));
                }
            }
            out = add(out, forceAtBridge);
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
        if (transient.attackPickup != 0) {
            float velocity = av;
            if constexpr (impact)
                velocity += simd::get(force, 0) * simd::get(g[0].impulse, 0);
            float h = transient.ac * ax + transient.as * velocity;
            av = transient.ac * velocity - transient.as * ax;
            ax = h;
            separate += transient.attackPickup * ax;
            across += .38f * transient.attackPickup * av;
        }
        if constexpr (impact) {
            compression = xh - sum(y) - bShape * bx;
        }
        if (axial.groups)
            separate += axial.firstOnly ? axial.run<true>() : axial.run<false>();
        if constexpr (S == 3) {
            // Re[(u+iv)^2] rejects DC and retains the sum frequencies
            // of the three wires, distinct from the stiff second partial.
            if (transient.stretchGain > 0) {
                auto &z = g[0];
                float u = simd::get(z.x[0], 0) + simd::get(z.x[1], 0) + simd::get(z.x[2], 0);
                float v = simd::get(z.v[0], 0) + simd::get(z.v[1], 0) + simd::get(z.v[2], 0);
                separate += transient.stretchGain * (u * u - v * v);
            }
        }
        bridgeDrive = sum(drive) + separate;
        return sum(out) + separate;
    }
    ATELIER_FORCE_INLINE void mixOne(float *l, float *r, float *bass, float *longBridge, BridgeField &field,
                              int i, float a, float stereo, float drive) const {
        const float position = 2 * bassShare - 1;
        l[i] += a * (1 - pan) + stereo;
        r[i] += a * (1 + pan) - stereo;
        bass[i] += drive * bassShare;
        longBridge[i] += drive * (1 - bassShare);
        // Project the motion at the source, before dispersion on the
        // path to the listener. No room or passive signal feeds back.
        const float load = .70f * a + .30f * drive;
        field.common[i] += load;
        field.contrast[i] += position * load;
        field.local[midi - 21][i] = load;
    }
#ifdef ATELIER_WIDE
    // Keep the key order of all sums. Within this key only, eight independent
    // sample positions can be projected together after the recurrence.
    struct Output {
        alignas(32) float tone[BridgeField::frames], stereo[BridgeField::frames], drive[BridgeField::frames];
    };
    void mixBlock(float *l, float *r, float *bass, float *longBridge, BridgeField &field,
                  const Output &z, int n) const {
        const float position = 2 * bassShare - 1;
        int i = 0;
        for (; i + lanes <= n; i += lanes) {
            auto accumulate = [i](float *dst, V value) {
                _mm256_storeu_ps(dst + i, add(_mm256_loadu_ps(dst + i), value));
            };
            V a = _mm256_load_ps(z.tone + i);
            V stereo = _mm256_load_ps(z.stereo + i);
            V drive = _mm256_load_ps(z.drive + i);
            accumulate(l, add(mul(a, splat(1 - pan)), stereo));
            accumulate(r, sub(mul(a, splat(1 + pan)), stereo));
            accumulate(bass, mul(drive, splat(bassShare)));
            accumulate(longBridge, mul(drive, splat(1 - bassShare)));
            V load = add(mul(splat(.70f), a), mul(splat(.30f), drive));
            accumulate(field.common.data(), load);
            accumulate(field.contrast.data(), mul(splat(position), load));
            _mm256_storeu_ps(field.local[midi - 21].data() + i, load);
        }
        for (; i < n; ++i)
            mixOne(l, r, bass, longBridge, field, i, z.tone[i], z.stereo[i], z.drive[i]);
    }
#endif
    template <int S> ATELIER_FORCE_INLINE void observe(float a) {
        float travel = std::abs(simd::get(g[0].x[S - 1], 0)) + .5f * std::abs(simd::get(g[0].x[S - 1], 1));
        motion += (travel - motion) * (90 * dt);
        quiet = std::abs(a) + std::abs(across) < .0000005f ? quiet + dt : 0;
        --life;
    }
    enum class Rail { full, partial, other };
    enum class Blow { off, weighted, uniform };
#ifdef ATELIER_WIDE
    // A contact lasts at most 50 ms after strike resets quiet and life.
    // Require a full block of headroom independently of that invariant.
    // Weighted groups become expensive once some hammers are in
    // free flight. Include launch (zero compression), skip a gap at
    // block entry. This only selects a solver, never retires a hammer.
    bool batchable() const {
        return contact && life > BridgeField::frames && quiet < .1f && damperState->raised() && pedalLoss == 0 &&
               slideLoss == 0 && (compression >= 0 || uniformWeights());
    }
    bool uniformWeights() const {
        return contactWeight[0] == 1 && (strings < 2 || contactWeight[1] == 1) &&
               (strings < 3 || contactWeight[2] == 1);
    }
    template <int S, Loss phase, bool uniform = true>
    static void renderFour(Key *const *k, Output (&output)[4], float *l, float *r, int n, float *bass,
                           float *longBridge, BridgeField &field) {
        // Predictions read no other key. Contact and upper accumulate in
        // key order, and mixing is still ordered for each sample.
        auto pack = [k](auto read) { return _mm_setr_ps(read(*k[0]), read(*k[1]), read(*k[2]), read(*k[3])); };
        ContactBatch batch{pack([](Key &x) { return x.compliance; }), _mm_set1_ps(k[0]->dt),
                           pack([](Key &x) { return x.stiffnessN; }), pack([](Key &x) { return x.felt.power; }),
                           pack([](Key &x) { return x.felt.hysteresis; })};
        for (int i = 0; i < n; ++i) {
            __m128 forces{};
            const bool all = k[0]->contact && k[1]->contact && k[2]->contact && k[3]->contact;
            // As soon as one hammer retires, finish the block with the
            // individual solvers. No event or prediction crosses a block.
            if (all) {
                alignas(16) float free[4];
                for (int j = 0; j < 4; ++j)
                    free[j] = k[j]->predict<S, uniform>();
                forces = batch.solve(_mm_load_ps(free), pack([](Key &x) { return x.compression; }));
            }
            for (int j = 0; j < 4; ++j) {
                auto &x = *k[j];
                damperHeight(x.liftFromKey, x.fallStep, true);
                const float loss = x.extraLoss;
                if constexpr (phase == Loss::blowOnly) {
                    // A mixed group can include a course that would have
                    // used Loss::none. Preserve even its signed zero.
                    // A weighted strike always uses blowOnly, even at zero.
                    if (!uniform || loss != 0.f)
                        x.extraLoss = loss < 3.e-8f ? 0.f : loss * x.lossRetention;
                }
                float a;
                if (x.contact) {
                    float push = all ? simd::get(forces, j) : x.hammer<S, uniform>();
                    a = x.step<S, true, phase, uniform>(loss, field.contact[i], field.upper[i], push);
                } else
                    a = x.step<S, false, phase>(loss, field.contact[i], field.upper[i]);
                x.observe<S>(a);
                output[j].tone[i] = a;
                output[j].stereo[i] = x.across;
                output[j].drive[i] = x.bridgeDrive;
            }
        }
        for (int j = 0; j < 4; ++j)
            k[j]->mixBlock(l, r, bass, longBridge, field, output[j], n);
    }
#endif

    template <int S>
    void run(float *l, float *r, int frames, const float *lift, float *bass, float *longBridge,
             BridgeField &field, Rail rail = Rail::other) {
        // With continuous full clearance both target losses are zero.
        // Wait until the smoothed losses have actually reached zero.
        const bool clear = rail == Rail::full || (rail == Rail::partial && damperState->raised());
        if (lanes != 8 || !clear || pedalLoss != 0 || slideLoss != 0) {
            render<S, Loss::general>(l, r, frames, lift, bass, longBridge, field);
        } else if constexpr (lanes == 8) {
            if (contact) {
                // Weights are frozen at strike time. Colour tracking can
                // still be active on an unshifted repeated strike.
                const bool uniform = contactWeight[0] == 1 && (S == 1 || contactWeight[1] == 1) &&
                                     (S < 3 || contactWeight[2] == 1);
                if (!uniform)
                    render<S, Loss::blowOnly, Blow::weighted>(l, r, frames, lift, bass, longBridge, field);
                else if (extraLoss == 0)
                    render<S, Loss::none, Blow::uniform>(l, r, frames, lift, bass, longBridge, field);
                else
                    render<S, Loss::blowOnly, Blow::uniform>(l, r, frames, lift, bass, longBridge, field);
            } else if (extraLoss == 0) {
                render<S, Loss::none>(l, r, frames, lift, bass, longBridge, field);
            } else {
                render<S, Loss::blowOnly>(l, r, frames, lift, bass, longBridge, field);
            }
        }
        if (life <= 0 || quiet > .12f) {
            axial.clear();
            local.x = local.v = zero();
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

    template <int S, Loss phase, Blow blow = Blow::off>
    void render(float *l, float *r, int frames, const float *lift, float *bass, float *longBridge,
                BridgeField &field) {
        const bool supported = damperState->raised();
        auto finger = damperState->finger;
#ifdef ATELIER_WIDE
        Output z;
        int end = 0;
#endif
        for (int i = 0; i < frames; ++i) {
            float a;
            if constexpr (phase == Loss::general) {
                // Key and rail independently support the damper. On release it
                // falls onto whichever support is higher. No reset on repedal.
                float gap = std::max(finger.advance(liftFromKey, fallStep, supported), lift[i]);
                updateFoot(gap, dampRate, motion, excursionScale, dt, pedalLoss, slideLoss);
                float loss = pedalLoss + extraLoss;
                extraLoss = extraLoss < 3.e-8f ? 0.f : extraLoss * lossRetention;
                a = contact ? step<S, true>(loss, field.contact[i], field.upper[i], hammer<S, false>())
                            : (loss == 0 ? step<S, false, Loss::none>(0, field.contact[i], field.upper[i])
                                         : step<S, false>(loss, field.contact[i], field.upper[i]));
            } else {
                // The key can still be falling towards the raised rail.
                finger.advance(liftFromKey, fallStep, supported);
                const float loss = extraLoss;
                if constexpr (phase == Loss::blowOnly)
                    extraLoss = extraLoss < 3.e-8f ? 0.f : extraLoss * lossRetention;
                // Retire the hammer on the original sample, including
                // when the contact ends in the middle of this block.
                if (blow != Blow::off && contact)
                    a = step<S, true, phase, blow == Blow::uniform>(
                        loss, field.contact[i], field.upper[i], hammer<S, blow == Blow::uniform>());
                else
                    a = step<S, false, phase>(loss, field.contact[i], field.upper[i]);
            }
            observe<S>(a);
#ifdef ATELIER_WIDE
            z.tone[i] = a;
            z.stereo[i] = across;
            z.drive[i] = bridgeDrive;
            end = i + 1;
#else
            mixOne(l, r, bass, longBridge, field, i, a, across, bridgeDrive);
#endif
            if (life <= 0 || quiet > .12f)
                break;
        }
#ifdef ATELIER_WIDE
        mixBlock(l, r, bass, longBridge, field, z, end);
#endif
    }
};

struct Bank final : Strings {
    std::array<Key, 88> keys{};
#ifdef ATELIER_WIDE
    // Reuse across all groups. Avoid touching a fresh 3 KiB of callback
    // stack on the first large chord.
    Key::Output scratch[4]{};
#endif
    __m128 delay[8]{}, pole{};
    std::array<ForceHistory, 88> histories{};
    explicit Bank(int rate) {
        pole = _mm_set1_ps(std::exp(-2 * pi * 160.f / rate));
        for (int i = 0; i < 88; ++i) {
            keys[i].damperState = &dampers[i];
            keys[i].init(i + 21, float(rate));
            // All sample instants in [0, 8 ms), including 353 at 44.1 kHz.
            histories[i].window = (8 * rate + 999) / 1000;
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
    void inspect(Mechanism &out) const noexcept override {
        for (int i = 0; i < 88; ++i) {
            const auto &key = keys[i];
            auto &course = out.courses[i];
            course.observedModes = key.observedModes;
            course.firstLoad = course.strike ? key.contactWeight[0] : 1.f;
            course.impact = key.impactDelay < 0 ? -1.f : std::max(0.f, course.elapsed - key.impactDelay * key.dt);
            course.vibration = 0.f;
            if (!key.life)
                continue;
            // x and v are quadrature coordinates in m/s. Divide the first
            // three modal radii by their order for a displacement indicator
            // relative to this register. Sum squares so unisons cannot cancel.
            const auto &g = key.g[0];
            float energy = 0;
            for (int n = 0; n < 3; ++n) {
                float wires = 0;
                for (int j = 0; j < key.strings; ++j) {
                    const float x = simd::get(g.x[j], n), v = simd::get(g.v[j], n);
                    wires += x * x + v * v;
                }
                energy += wires / float((n + 1) * (n + 1));
            }
            const float radius = std::sqrt(energy / key.strings);
            course.vibration = std::sqrt(radius / (.12f + radius));
        }
    }
    bool inspectUnison(int index, Unison &out) const noexcept override {
        const auto &key = keys[index];
        if (key.life <= 0)
            return false;
        static_assert(lanes >= 4);
        const auto &g = key.g[0];
        out.wires = key.strings;
        out.modes = key.observedModes;
        for (int n = 0; n < out.modes; ++n) {
            for (int j = 0; j < out.wires; ++j) {
                out.x[n][j] = simd::get(g.x[j], n);
                out.v[n][j] = simd::get(g.v[j], n);
            }
        }
        return true;
    }
    void forgetContacts() noexcept override {
        for (auto &key : keys)
            key.history = nullptr;
    }
    bool inspectContact(int index, HammerTrace &out) const noexcept override {
        const auto &key = keys[index];
        if (!key.history)
            return false;
        const auto &totals = key.history->totals;
        out.delay = key.impactDelay < 0 ? -1.f : key.impactDelay * key.dt;
        out.peak = totals.peak;
        out.impulse = float(totals.sum * key.dt);
        out.duration = totals.loaded * key.dt;
        out.count = totals.count;
        out.complete = !key.contact;
        out.truncated = totals.truncated;
        std::copy_n(key.history->force.begin(), totals.count, out.force.begin());
        return true;
    }
    float strike(int key, float velocity, float soft, float brightness) override {
        if (observing) {
            histories[key].totals = {};
            keys[key].history = &histories[key];
        }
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
        auto rail = Key::Rail::other;
#ifdef ATELIER_WIDE
        // Check full clearance once per block. For out-of-range heights
        // retain the ordinary per-sample maximum even on supported keys.
        rail = Key::Rail::full;
        for (int i = 0; i < n; ++i) {
            if (!(lift[i] >= 0 && lift[i] <= 1)) {
                rail = Key::Rail::other;
                break;
            }
            if (lift[i] != 1)
                rail = Key::Rail::partial;
        }
#endif
        for (unsigned id = 0; id < keys.size(); ++id) {
            auto &key = keys[id];
            // At this point only single and double courses have accumulated.
            // Process the tail even when every bass key has gone quiet.
            if (key.midi == firstTrichord)
                disperse(l, r, n, bass, longBridge);
            if (key.life > 0) {
#ifdef ATELIER_WIDE
                // Gaps are silent. Never pass another sounding key or
                // cross the boundary where the bass field is dispersed.
                if (key.contact && rail != Key::Rail::other && key.batchable()) {
                    Key *group[4]{&key};
                    unsigned last = id, count = 1;
                    const bool uniform = key.uniformWeights();
                    bool none = key.extraLoss == 0;
                    while (count < 4 && ++last < keys.size()) {
                        auto &next = keys[last];
                        if (key.strings != next.strings)
                            break;
                        if (next.life <= 0)
                            continue;
                        if (!next.batchable() || next.uniformWeights() != uniform)
                            break;
                        none &= next.extraLoss == 0;
                        group[count++] = &next;
                    }
                    if (count == 4 && (none || key.strings == 3)) {
                        // Shift may differ across the four keys. Each prediction,
                        // impulse and projection uses that key's launch weights.
                        if (!uniform && key.strings == 2)
                            Key::renderFour<2, Key::Loss::blowOnly, false>(group, scratch, l, r, n, bass, longBridge, bridge);
                        else if (!uniform)
                            Key::renderFour<3, Key::Loss::blowOnly, false>(group, scratch, l, r, n, bass, longBridge, bridge);
                        else if (key.strings == 1)
                            Key::renderFour<1, Key::Loss::none>(group, scratch, l, r, n, bass, longBridge, bridge);
                        else if (key.strings == 2)
                            Key::renderFour<2, Key::Loss::none>(group, scratch, l, r, n, bass, longBridge, bridge);
                        else if (none)
                            Key::renderFour<3, Key::Loss::none>(group, scratch, l, r, n, bass, longBridge, bridge);
                        else
                            Key::renderFour<3, Key::Loss::blowOnly>(group, scratch, l, r, n, bass, longBridge, bridge);
                        id = last;
                        continue;
                    }
                }
#endif
                switch (key.strings) {
                case 1:
                    key.run<1>(l, r, n, lift, bass, longBridge, bridge, rail);
                    break;
                case 2:
                    key.run<2>(l, r, n, lift, bass, longBridge, bridge, rail);
                    break;
                default:
                    key.run<3>(l, r, n, lift, bass, longBridge, bridge, rail);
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
