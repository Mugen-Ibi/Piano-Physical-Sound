// R41i. This header lives in the host, never the render callback.
#pragma once
#include "shadow.h"
#include <array>
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <type_traits>

namespace played {
using U = unsigned;
using Read = U (*)(void *, U);
struct Hit {
    Contact input;
    float force;
    U key;
};
static_assert(sizeof(Hit) == 36 && std::is_trivially_copyable_v<Hit>);

inline void check(bool ok, const char *why) {
    if (!ok) {
        std::fprintf(stderr, "Played probe failed (%s)\n", why);
        std::exit(5);
    }
}

// Inputs, not the rounded intermediate midpoint, define the reference model.
struct Law {
    double m, c, k, exponent, v, drag;
    explicit Law(const Contact &i) :
        m(500. * (double(i.freeCompression) + i.compression)), c(500. * i.compliance),
        k(i.stiffnessN), exponent(i.power),
        v(1. + (double(i.freeCompression) - i.compression) * i.hysteresis / i.dt),
        drag(double(i.hysteresis) * i.compliance / i.dt) {}

    struct Value {
        double residual, negativeSlope;
    };
    Value force(double f) const {
        const double mm = m - c * f;
        if (mm <= 0.)
            return {-f, 1.};
        const double d = v - drag * f;
        const double a = double(.18f), b = double(1.9f);
        const double factor = std::clamp(d, a, b);
        const double spring = k * std::pow(mm, exponent);
        return {spring * factor - f, 1. + spring * (c * exponent * factor / mm +
            ((d > a && d < b) ? drag : 0.))};
    }
    // Bracket the root on [0,950]. f -> S(f) is non-increasing. Between the
    // bracket and |S(f)-f| we have two independent stopping bounds in N.
    double root(double f, Value p) const {
        if (m <= 0.)
            return 0.;
        double lo = 0., hi = 950.;
        for (int j = 0; j < 80; ++j) {
            check(std::isfinite(p.residual) && std::isfinite(p.negativeSlope) &&
                  p.negativeSlope >= 1., "reference function");
            if (std::abs(p.residual) <= 1.e-12 || (f == 950. && p.residual >= 0.))
                return f;
            if (p.residual > 0.)
                lo = f;
            else
                hi = f;
            if (hi - lo < 2.e-12)
                return (lo + hi) * .5;
            const double next = f + p.residual / p.negativeSlope;
            if (next >= 950. && hi == 950.)
                f = hi;
            else if (j >= 12 || next <= lo || next >= hi)
                f = .5 * (lo + hi);
            else
                f = next;
            p = force(f);
        }
        check(false, "reference root failed to converge");
        return -1.;
    }
};

struct Worst {
    double magnitude{-1.}, solution{};
    U phase{}, index{};
    Hit hit{};
    ContactTrace trace{};
    void consider(double value, double ref, U stage, U row, Hit h, ContactTrace t) {
        if (value > magnitude)
            *this = {value, ref, stage, row, h, t};
    }
    void write(std::FILE *fp) const {
        std::fprintf(fp, " %.17g %.17g %u %u %d %d", magnitude, solution,
                     phase, index, trace.iterations, trace.stalls);
        for (const U word : std::bit_cast<std::array<U, 9>>(hit))
            std::fprintf(fp, " %u", word);
    }
};
constexpr std::array<double, 4> levels{.00002, .001, .1, 1.};
struct Tally {
    U count{}, limit{}, positive{}, seven{};
    U iterations[8]{}, residuals[4]{}, errors[4]{};
    Worst highestResidual, highestError;
    void add(U stage, U row, Hit h, ContactTrace t) {
        const double f = h.force;
        Law law(h.input);
        const auto value = law.force(f);
        const double solution = law.root(f, value);
        const double r = std::abs(std::min(value.residual, 950. - f));
        const double e = std::abs(solution - f);
        check(solution >= 0. && solution <= 950. && std::isfinite(r) && e <= r + 5.e-9,
              "root or error bound");
        ++count;
        limit += f == 950.;
        positive += f > 0.;
        seven += t.iterations == 7;
        ++iterations[t.iterations];
        for (U k = 0; k < levels.size(); ++k) {
            residuals[k] += r > levels[k];
            errors[k] += e > levels[k];
        }
        highestResidual.consider(r, solution, stage, row, h, t);
        highestError.consider(e, solution, stage, row, h, t);
    }
    void write(std::FILE *fp, U id, U kind) const {
        if (count == 0)
            return;
        std::fprintf(fp, "%u %u %u %u %u %u", id, kind, count, limit, positive, seven);
        for (auto a : iterations) std::fprintf(fp, " %u", a);
        for (auto a : residuals) std::fprintf(fp, " %u", a);
        for (auto a : errors) std::fprintf(fp, " %u", a);
        highestResidual.write(fp);
        highestError.write(fp);
        std::fputc('\n', fp);
    }
};

inline std::array<Tally, 5> events;
inline Hit buffer[1024 * 88];
inline std::FILE *file{};
inline U current{}, nextStage{}, slots{}, captured{};

inline void save() {
    check(file && captured && nextStage && captured <= slots, "missing history");
    // A negative kind marks the coverage row of the completed history.
    std::fprintf(file, "%u -1 %u %u %u\n", current, nextStage, slots, captured);
    for (U k = 0; k < events.size(); ++k)
        events[k].write(file, current, k);
    check(!std::ferror(file), "observation write");
    events = {};
    slots = nextStage = captured = 0;
}

inline void done() {
    save();
    check(std::fclose(file) == 0, "observation close");
}

inline void collect(Read read, U id, U stage, U frames) {
    if (!file) {
        check(!id && !stage, "first history");
        file = std::fopen("played.txt", "wbx");
        check(file != nullptr, "observation create");
    } else if (id != current) {
        check(id == current + 1, "history order");
        save();
        current = id;
    }
    check(stage == nextStage++, "stage order");
    U n = read(buffer, U(sizeof(buffer)));
    check(n <= 88u * frames, "buffer capacity");
    slots += 88u * frames;
    captured += n;
    const unsigned saved = _mm_getcsr();
    check((saved & 0xffc0) == 0x1f80, "observer expects nearest");
    _mm_setcsr(saved | 0x8040); // match DAZ and FTZ inside the render callback
    U perKey[88]{};
    for (U k = 0; k < n; ++k) {
        const Hit &h = buffer[k];
        check(h.key >= 21 && h.key <= 108 && ++perKey[h.key - 21] <= frames, "key coverage");
        for (const float x : std::bit_cast<std::array<float, 7>>(h.input))
            check(std::isfinite(x), "finite contact values");
        check(h.force >= 0 && h.force <= 950 && h.input.compliance > 0 && h.input.dt > 0 &&
              h.input.stiffnessN > 0 && h.input.power > 1 && h.input.hysteresis >= 0, "parameters");
        ContactTrace t;
        const float x = solveContact(h.input, t);
        check(std::bit_cast<U>(x) == std::bit_cast<U>(h.force), "force replay");
        check(t.reason <= 4 && t.iterations >= 0 && t.iterations <= 7 &&
              ((t.iterations == 0) == (t.reason == 0)) &&
              (t.reason != 4 || t.iterations == 7) &&
              (t.stalls == int(t.reason == 2)), "iteration record");
        events[t.reason].add(stage, k, h, t);
    }
    _mm_setcsr(saved);
}
} // namespace played
