// R38c. Injected only in an isolated experimental copy of strings.cpp.
// Compiled twice, once per native width. No run-time scheme selection.
namespace transport {
static constexpr bool split = R38_VELOCITY;
static constexpr auto material = R38_HISTORY ? coupled::Model::corrected : coupled::Model::secant;

struct Oscillator {
    V cosine{}, sine{}, radius{};
    V equilibrium{}, gx{}, gv{};

    void set(int j, double c, double s, double impulse) {
        const double r = std::hypot(c, s);
        const double theta = std::atan2(s, c);
        if (r == 0 || theta == 0)
            return; // Unused lanes remain zero.
        const double b = impulse / theta;
        const double half = std::sin(.5 * theta);
        simd::set(cosine, j, float(split ? c / r : c));
        simd::set(sine, j, float(split ? s / r : s));
        simd::set(radius, j, float(r));
        simd::set(equilibrium, j, float(b));
        simd::set(gx, j, float((split ? 2 * half * half : 1 - c) * b));
        simd::set(gv, j, float((split ? s / r : s) * b));
    }
};

struct Bundle {
    Oscillator normal[3], side;

    void initialize(const Group &z, int strings) {
        for (int lane = 0; lane < lanes; ++lane) {
            auto at = [&](V x) { return simd::get(x, lane); };
            for (int j = 0; j < strings; ++j)
                normal[j].set(lane, at(z.c[j]), at(z.s[j]), at(z.impulse));
            side.set(lane, at(z.hc), at(z.hs), at(z.impulse));
        }
    }
};

struct Result {
    // For prediction, x and compliance are the projected displacement
    // and its derivative w.r.t. F, evaluated *after* the losses.
    // For advance, x and v are the unweighted taps to the radiators.
    V x{}, v{}, compliance{};
};

struct Decay {
    V normal, side;
    Decay(V free, V felt, float pedal, float slide)
        : normal(sub(free, mul(splat(pedal), felt))), side(sub(free, mul(splat(slide), felt))) {}
};

// S is either the full normal unison or one lateral oscillator. A null
// weight pointer indicates a single lateral oscillator. Do not remove
// an unstruck string from L or from the energy.
template<int S, bool normal, bool predict, bool loaded>
ATELIER_FORCE_INLINE Result propagate(const Oscillator *m, V *pos, V *vel, V d, V leak,
                                     const float *weights, V force) {
    static_assert(loaded || !predict);
    static_assert(normal || S == 1);
    V v[S], x[S], u[S], g[S], eq[S];
    V total = zero(), grad = zero(), shift = zero(), sumV = zero();
    for (int j = 0; j < S; ++j) {
        if constexpr (split) {
            v[j] = mul(m[j].radius, vel[j]);
            total = add(total, v[j]);
        } else {
            v[j] = vel[j];
        }
    }
    const V overlap = mul(leak, total);
    total = zero();
    const V complement = sub(splat(1), d);
    for (int j = 0; j < S; ++j) {
        const auto &mode = m[j];
        if constexpr (split)
            v[j] = mul(d, sub(v[j], overlap));
        x[j] = add(mul(mode.cosine, pos[j]), mul(mode.sine, v[j]));
        if constexpr (!predict)
            u[j] = sub(mul(mode.cosine, v[j]), mul(mode.sine, pos[j]));
        if constexpr (loaded) {
            const V w = normal ? splat(weights[j]) : splat(1);
            g[j] = mul(w, mode.gx);
            if constexpr (!split) {
                eq[j] = mul(w, mode.equilibrium);
                shift = add(shift, eq[j]);
            }
            if constexpr (predict) {
                grad = add(grad, g[j]);
            } else {
                x[j] = add(x[j], mul(force, g[j]));
                u[j] = add(u[j], mul(mul(w, mode.gv), force));
            }
        }
        total = add(total, x[j]);
        if constexpr (!predict)
            sumV = add(sumV, u[j]);
    }
    // The A branch applies L,d around B F. Expand to avoid x-B F.
    // The B branch applies the second velocity-only loss at fixed x.
    V beforeLeak = sumV;
    if constexpr (split && !predict) {
        beforeLeak = zero();
        for (int j = 0; j < S; ++j) {
            u[j] = mul(m[j].radius, u[j]);
            beforeLeak = add(beforeLeak, u[j]);
        }
    }
    const V common = mul(total, leak);
    const V commonV = mul(beforeLeak, leak);
    const V commonB = mul(d, mul(shift, leak));
    const V commonG = mul(grad, leak);
    Result r;
    for (int j = 0; j < S; ++j) {
        V value = x[j];
        if constexpr (!split)
            value = mul(d, sub(value, common));
        V extra = zero();
        if constexpr (!split && loaded)
            extra = add(mul(complement, eq[j]), commonB);

        if constexpr (predict) {
            const V w = normal ? splat(weights[j]) : splat(1);
            V gx = g[j];
            if constexpr (!split)
                gx = add(mul(d, sub(gx, commonG)), extra);
            r.x = add(r.x, mul(w, value));
            r.compliance = add(r.compliance, mul(w, gx));
        } else {
            if constexpr (loaded && !split)
                value = add(value, mul(force, extra));
            pos[j] = value;
            vel[j] = mul(d, sub(u[j], commonV));
        }
    }
    if constexpr (!predict) {
        r.x = total;
        r.v = sumV;
    }
    return r;
}

template<bool predict, bool loaded>
ATELIER_FORCE_INLINE Result single(const Oscillator &m, V &x, V &v, V d, V force) {
    return propagate<1, false, predict, loaded>(&m, &x, &v, d, zero(), nullptr, force);
}
} // namespace transport
