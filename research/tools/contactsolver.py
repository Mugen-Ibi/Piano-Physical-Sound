"""Reproduce the R16 contact solver diagnostics using a temporary Windows MSVC x64 build.

Only the supplied source and header are compiled. No audio files or devices are involved.
Every CSV row describes the last strike. Grids 0 and 5 measure endpoint energy only.
"""
import argparse
import csv
import json
import math
from pathlib import Path
import shutil
import subprocess
import string_probe


ROOT = Path(__file__).resolve().parents[2]
DRIVER = r"""
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include <cmath>
#include "observed.cpp"
using namespace piano::physics;
// R14 adds a shallow dissipative term. Keep the same observer usable on the baseline.
template <class T> double dragScale(const T &k) {
    if constexpr (requires { k.surfaceDrag; })
        return k.surfaceDrag;
    return 0.;
}
namespace piano::physics {
namespace {
double sq(double x) { return x * x; }
// Per-mode energy metric using the angular increment of the actual rotation.
struct Mass {
    double m[96][5]{};
    void init(Key &k) {
        for (int g = 0; g < k.count; ++g) {
            auto &z = k.g[g];
            for (int i = 0; i < lanes; ++i) {
                int n = g * lanes + i;
                double a = lane(z.impulse, i);
                if (!a)
                    continue;
                for (int j = 0; j < k.strings; ++j)
                    m[n][j] =
                        std::atan2(double(lane(z.s[j], i)), double(lane(z.c[j], i))) * lane(z.shape, i) / a;
                m[n][3] =
                    std::atan2(double(lane(z.hs, i)), double(lane(z.hc, i))) * lane(z.hProjection, i) / a;
                if (!n)
                    m[0][4] = std::atan2(double(k.bs), double(k.bc)) * k.bShape / a;
            }
        }
    }
    double modal(Key &k) const {
        double e = m[0][4] * (sq(k.bx) + sq(k.bv));
        for (int g = 0; g < k.count; ++g) {
            auto &z = k.g[g];
            for (int i = 0; i < lanes; ++i) {
                auto p = m[g * lanes + i];
                for (int j = 0; j < k.strings; ++j)
                    e += p[j] * (sq(lane(z.x[j], i)) + sq(lane(z.v[j], i)));
                e += p[3] * (sq(lane(z.hx, i)) + sq(lane(z.hv, i)));
            }
        }
        return .5 * e;
    }
} massTable;
double potential(const Key &k, double x) {
    return x > 0 ? k.stiffnessN * std::pow(1000 * x, double(k.power)) * x / (1. + k.power) : 0.;
}
double kinetic(Key &k) { return .5 * k.mass * sq(k.vh) + massTable.modal(k); }
struct Log {
    int n{}, active{}, iterations{}, high{}, cap{}, first{-1}, last{-1}, hits{}, peakIt{}, tiny{}, stalled{};
    double t{}, sum{}, p{}, w{}, residual{}, invalid{}, err{}, abswork{}, d0{}, e0{}, prev{}, increase{},
        pos{}, drift{}, excess{}, dmax{}, maxw{}, dxerr{};
    bool enabled{}, detailed{}, trace{}, was{};
} book;
// Distinguish constitutive residual at the predicted displacement from actual work.
void record(Key &k, float push) {
    if (!book.enabled)
        return;
    double f = push, d = k.compression, d0 = book.d0;
    if (!(f >= 0 && f <= 950 && std::isfinite(d)))
        std::abort();
    double df = recordedPrediction - k.compliance * f;
    book.dxerr = std::max(book.dxerr, std::abs(df - d));
    if (push > 0 || std::max(d0, df) > 0) {
        double c = .5 * (df + d0);
        double ref = 0;
        if constexpr (usingGradient) {
            if (df != d0)
                ref = (potential(k, df) - potential(k, d0)) / (df - d0);
            else
                ref = k.stiffnessN * std::pow(1000 * std::max(0., c), double(k.power));
        } else
            ref = k.stiffnessN * std::pow(1000 * std::max(0., c), double(k.power));
        double mm = 1000 * std::max(c, 0.), change = (df - d0) / k.dt;
        double drag = dragScale(k) * mm * .010 / sq(.010 + mm);
        double expected = std::clamp(ref * std::clamp(1. + k.hysteresis * change, .18, 1.9) +
                                     drag * change, 0., 950.);
        double difference = std::abs(expected - f);
        if (difference > book.residual) {
            book.residual = difference;
            book.peakIt = book.n;
        }
        book.err += difference * k.dt;
        if (!push && expected > 0)
            ++book.tiny;
        if (push > 0 && c <= 0 && !usingGradient)
            ++book.invalid;
    }
    if (push > 0) {
        if (book.first < 0)
            book.first = book.n;
        if (!book.was)
            ++book.hits;
        book.last = book.n;
        ++book.active;
        if (push >= 949.9f)
            ++book.cap;
        book.p = std::max(book.p, f);
        book.sum += f * k.dt;
        book.t += (book.n + .5) * f * k.dt * k.dt;
    }
    book.high = std::max(book.high, iters);
    book.iterations += iters;
    book.stalled += stalls;
    book.was = push > 0;
    book.dmax = std::max(d, book.dmax);
    book.w += f * (d - d0);
    book.abswork += std::abs(f * (d - d0));
    if (book.detailed) {
        double u = potential(k, d), energy = kinetic(k) + u, balance = energy - book.prev;
        book.increase = std::max(book.increase, balance);
        book.pos += std::max(0., balance);
        book.drift = std::max(book.drift, energy - book.e0);
        book.excess += std::max(0., u - potential(k, d0) - f * (d - d0));
        book.maxw = std::max(book.maxw, u - potential(k, d0) - f * (d - d0));
        if (book.trace)
            std::printf("%d,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%.17g,%d,%d,%.17g,%.17g,%.17g,%."
                        "17g,%.17g,%.17g\n",
                        book.n, d0, d, recordedPrediction, f, book.residual, book.w, u, energy, k.vh, iters, stalls,
                        k.compliance, k.dt, k.stiffnessN, k.power, k.hysteresis, dragScale(k));
        book.prev = energy;
    }
    book.d0 = d;
    ++book.n;
}
} // namespace
} // namespace piano::physics
BridgeField field;
void run(Key &k, int n) {
    float lift[64], x[256]{};
    std::fill_n(lift, 64, 1.f);
    for (int i = 0; i < n; i += 64) {
        int count = std::min(n - i, 64);
        if (k.strings == 1)
            k.run<1>(x, x + 64, count, lift, x + 128, x + 192, field);
        if (k.strings == 2)
            k.run<2>(x, x + 64, count, lift, x + 128, x + 192, field);
        if (k.strings == 3)
            k.run<3>(x, x + 64, count, lift, x + 128, x + 192, field);
        if (book.enabled && !k.contact)
            break;
    }
}
void measure(Key k, int rate, int v, float soft, float bright, int steps = 0, int prior = 0,
             bool detail = false, bool trace = false) {
    double speed = k.strike(float(v), soft, bright);
    book = {};
    book.prev = book.e0 = kinetic(k);
    book.enabled = true;
    book.detailed = detail;
    book.trace = trace;
    run(k, k.contact);
    book.enabled = false;
    double final = kinetic(k) + potential(k, k.compression);
    if (!(final >= 0 && std::isfinite(final)))
        std::abort();
    if (trace)
        return;
    std::printf("%d,%d,%d,%.3g,%.3g,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,%d,"
                "%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,%.10g,"
                "%.10g,%.10g,%.10g,%.10g,%.10g,%.10g\n",
                rate, k.midi, v, soft, bright, steps, prior, book.n, book.active, book.first, book.last,
                book.hits, book.iterations, book.high, book.cap, book.peakIt, book.tiny, book.stalled,
                int(book.invalid), speed, k.vh, book.p, book.sum, book.t / std::max(1.e-20, book.sum), book.w,
                book.abswork, book.residual, book.err, book.e0, final / book.e0, book.increase / book.e0,
                book.pos / book.e0, book.drift / book.e0, book.excess / book.e0, book.maxw / book.e0,
                book.dxerr, book.dmax, k.compression,
                std::abs((speed - k.vh) * k.mass - book.sum) / (speed * k.mass), massTable.modal(k));
}
int main(int argc, char **argv) {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    if (argc < 3)
        return 2;
    int mode = std::atoi(argv[1]), rate = std::atoi(argv[2]);
    if (mode == 6 && argc < 8)
        return 2;
    if (mode != 3 && mode != 6)
        std::puts(
            "rate,k,v,s,b,interval,prior,n,active,first,last,hits,it,high,cap,peakIt,tiny,stalled,invalid,"
            "speed,end,peak,impulse,time,work,abswork,res,err,e0,ratio,increase,pos,drift,excess,maxw,dxerr,"
            "dmax,df,momentum,modal");
    else
        std::puts("i,x0,x1,xf,F,res,w,U,E,vh,it,stalled,c,dt,K,p,eta,surface");
    for (int key = 21; key <= 108; ++key) {
        Damper d;
        Key initial;
        initial.damperState = &d;
        initial.init(key, float(rate));
        massTable.init(initial);
        if (mode == 0 || mode == 1) {
            for (int v = 1; v <= 127; ++v)
                for (float soft : {0.f, 1.f})
                    for (float bright : {.5f, 1.f, 1.5f}) {
                        if (mode == 1 && v != 1 && v != 8 && v != 32 && v != 76 && v != 102 && v != 127)
                            continue;
                        measure(initial, rate, v, soft, bright, 0, 0, mode == 1);
                    }
        } else if (mode == 2) {
            for (float bright : {.5f, 1.5f}) {
                for (int prior : {1, 6}) {
                    Key current = initial;
                    int steps = 0;
                    for (int p = 0; p < prior; ++p) {
                        current.strike(127.f, 0, bright);
                        int delay = int(std::lround(.045 * rate));
                        run(current, delay);
                    }
                    for (int phase = 0; phase < 12; ++phase) {
                        int delta = int(std::lround(rate * phase / (12. * fundamental(key))));
                        run(current, delta - steps);
                        steps = delta;
                        for (int v : {1, 127})
                            for (float soft : {0.f, 1.f})
                                measure(current, rate, v, soft, bright, int(std::lround(.045 * rate)) + delta,
                                        prior, true);
                    }
                }
            }
        } else if (mode == 5) {
            for (float bright : {1.f, 1.5f})
                for (double seconds : {.07, .09, .12}) {
                    Key current = initial;
                    int delay = int(std::lround(seconds * rate));
                    for (int prior = 1; prior <= 12; ++prior) {
                        current.strike(127.f, 0, bright);
                        run(current, delay);
                        if (prior != 1 && prior != 3 && prior != 6 && prior != 12)
                            continue;
                        Key rotated = current;
                        int prev = 0;
                        for (int phase = 0; phase < 12; ++phase) {
                            int delta = int(std::lround(rate * phase / (12. * fundamental(key))));
                            run(rotated, delta - prev);
                            prev = delta;
                            measure(rotated, rate, 127, 0, bright, delay + delta, prior);
                        }
                    }
                }
        } else if (mode == 6 && key == std::atoi(argv[3])) {
            Key current = initial;
            float bright = float(std::atof(argv[4]));
            for (int i = 1; i <= std::atoi(argv[5]); ++i) {
                current.strike(127.f, 0, bright);
                run(current, std::atoi(argv[i == std::atoi(argv[5]) ? 7 : 6]));
            }
            measure(current, rate, 127, 0, bright, 0, 0, true, true);
        } else if (mode == 7) {
            if (key < 28 || key > 65)
                continue;
            for (int delay : {1, 2, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128}) {
                Key current = initial;
                for (int prior = 1; prior <= 512; ++prior) {
                    current.strike(127.f, 0, 1.5f);
                    run(current, delay);
                    if (prior == 128 || prior == 256 || prior == 512)
                        measure(current, rate, 127, 0, 1.5f, delay, prior, true);
                }
            }
        } else if (mode == 3 && argc >= 7 && key == std::atoi(argv[3]))
            measure(initial, rate, std::atoi(argv[4]), float(std::atof(argv[5])), float(std::atof(argv[6])),
                    0, 0, true, true);
        else if (mode == 4) {
            for (float bright : {.5f, 1.5f})
                for (int delay : {1, 8, 32, 128, 512}) {
                    Key current = initial;
                    for (int i = 1; i <= 64; ++i) {
                        current.strike(127.f, 0, bright);
                        run(current, delay);
                        if (i == 1 || i == 16 || i == 64)
                            for (int v : {1, 127})
                                measure(current, rate, v, 0, bright, delay, i, true);
                    }
                }
        }
    }
}
"""

REFERENCE = r"""
#include <cstdio>
#include <cstdlib>
#include <algorithm>
#include "strings.cpp"
using namespace piano::physics;
// R14 adds a shallow dissipative term. Keep the same observer usable on the baseline.
template <class T> double dragScale(const T &k) {
    if constexpr (requires { k.surfaceDrag; })
        return k.surfaceDrag;
    return 0.;
}
constexpr int limit = 4 * 96 + 1;
struct State {
    double x[limit], v[limit], y, u, r;
};
// Continuous reconstruction using the rates and rotations at a fixed 48 kHz.
// No kick, midpoint force, or discrete energy correction enters these stages.
struct Reference {
    int n = 0, s, normal;
    double rate[limit], omega[limit], shape[limit], kick[limit], loss[limit], fall;
    double stiffnessN, p, mass, eta, launch, extra, surface;
    Reference(Key k, int vel, float soft, float bright) {
        s = k.strings;
        launch = k.strike(float(vel), soft, bright);
        stiffnessN = k.stiffnessN;
        surface = dragScale(k);
        p = k.power;
        mass = k.mass;
        eta = k.hysteresis;
        extra = k.extraLoss / k.dt;
        fall = -std::log(double(k.lossRetention)) / k.dt;
        auto addMode = [&](double c, double z, double proj, double impulse, double common) {
            rate[n] = -.5 * std::log(c * c + z * z) / k.dt;
            omega[n] = std::atan2(z, c) / k.dt;
            shape[n] = proj;
            kick[n] = impulse / k.dt;
            loss[n] = -std::log(1. - s * common) / (s * k.dt);
            ++n;
        };
        for (int i = 0; i < k.count; ++i) {
            auto &g = k.g[i];
            for (int j = 0; j < lanes; ++j) {
                if (!lane(g.impulse, j))
                    continue;
                for (int w = 0; w < s; ++w)
                    addMode(lane(g.c[w], j), lane(g.s[w], j), double(k.contactWeight[w]) * lane(g.shape, j),
                            double(k.contactWeight[w]) * lane(g.impulse, j), lane(g.commonLoss, j));
            }
        }
        normal = n;
        for (int i = 0; i < k.count; ++i) {
            auto &g = k.g[i];
            for (int j = 0; j < lanes; ++j)
                if (lane(g.impulse, j))
                    addMode(lane(g.hc, j), lane(g.hs, j), lane(g.hProjection, j), lane(g.impulse, j), 0.);
        }
        if (k.bShape)
            addMode(k.bc, k.bs, k.bShape, lane(k.g[0].impulse, 0), 0.);
    }
    double step(const State &a, State &d) {
        double compression = a.y, change = a.u;
        for (int i = 0; i < n; ++i) {
            double damping = rate[i] + a.r;
            d.x[i] = omega[i] * a.v[i] - damping * a.x[i];
            d.v[i] = -omega[i] * a.x[i] - damping * a.v[i];
        }
        for (int i = 0; i < normal; i += s) {
            double sx = 0, sv = 0;
            for (int w = i; w < i + s; ++w) {
                sx += a.x[w];
                sv += a.v[w];
            }
            for (int w = i; w < i + s; ++w) {
                d.x[w] -= loss[i] * sx;
                d.v[w] -= loss[i] * sv;
            }
        }
        for (int i = 0; i < n; ++i) {
            compression -= shape[i] * a.x[i];
            change -= shape[i] * d.x[i];
        }
        double mm = 1000 * std::max(compression, 0.);
        double drag = surface * mm * .010 / ((mm + .010) * (mm + .010));
        double f = std::clamp(stiffnessN * std::pow(mm, p) * std::clamp(1. + eta * change, .18, 1.9)
                              + drag * change, 0., 950.);
        for (int i = 0; i < n; ++i)
            d.v[i] += kick[i] * f;
        d.y = a.u;
        d.u = -f / mass;
        d.r = -fall * a.r;
        return f;
    }
    void integrate(int rateHz, int midi, int vel, float soft, float bright) {
        State a{}, b, c, d, e, t;
        a.u = launch;
        a.r = extra;
        double peak = 0, impulse = 0, moment = 0;
        const double h = 1. / rateHz;
        auto stage = [&](const State &z, double dt) {
            for (int i = 0; i < n; ++i) {
                t.x[i] = a.x[i] + dt * z.x[i];
                t.v[i] = a.v[i] + dt * z.v[i];
            }
            t.y = a.y + dt * z.y;
            t.u = a.u + dt * z.u;
            t.r = a.r + dt * z.r;
        };
        for (int j = 0; j < rateHz / 50; ++j) {
            double f1 = step(a, b);
            stage(b, h * .5);
            double f2 = step(t, c);
            stage(c, h * .5);
            double f3 = step(t, d);
            stage(d, h);
            double f4 = step(t, e);
            peak = std::max({peak, f1, f2, f3, f4});
            impulse += h / 6 * (f1 + 2 * f2 + 2 * f3 + f4);
            moment += h * h / 6 * (j * f1 + (2 * j + 1) * (f2 + f3) + (j + 1) * f4);
            auto inc = [&](double A, double B, double C, double D) { return h / 6 * (A + 2 * (B + C) + D); };
            for (int i = 0; i < n; ++i) {
                a.x[i] += inc(b.x[i], c.x[i], d.x[i], e.x[i]);
                a.v[i] += inc(b.v[i], c.v[i], d.v[i], e.v[i]);
            }
            a.y += inc(b.y, c.y, d.y, e.y);
            a.u += inc(b.u, c.u, d.u, e.u);
            a.r += inc(b.r, c.r, d.r, e.r);
        }
        if (!(a.u < 0 && impulse > 0 && std::isfinite(peak)))
            std::abort();
        std::printf("%d,%d,%d,%g,%g,%.12g,%.12g,%.12g,%.12g,%.12g\n", rateHz, midi, vel, soft, bright, launch,
                    a.u, peak, impulse, moment / impulse);
    }
};
int main() {
    std::puts("rate,k,v,s,b,speed,end,peak,impulse,time");
    for (int key : {21, 29, 40, 48, 53, 60, 69, 72, 79, 88, 96, 100, 104, 105, 107, 108}) {
        Damper damper;
        Key k;
        k.damperState = &damper;
        k.init(key, 48000);
        for (int vel : {1, 32, 76, 127})
            for (float bright : {.5f, 1.f, 1.5f}) {
                float soft = bright < 1.f ? 1.f : 0.f;
                Reference ref(k, vel, soft, bright);
                for (int rate : {768000, 1536000})
                    ref.integrate(rate, key, vel, soft, bright);
            }
    }
}
"""

# Compare both bank implementations at the same instants, including the preparatory blows.
PAIRED = r"""
#include "strings.h"
#include <immintrin.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <random>
#include <cstring>
using namespace piano::physics;
float observed[2][64];
int hits[2];
void tap(int width, float f) {
    if (!(f >= 0 && f <= 950) || hits[width] >= 64)
        std::abort();
    observed[width][hits[width]++] = f;
}
struct Result {
    uint64_t total{}, positive{}, different{}, active{}, events{};
    double maxDf{}, e{}, diff{};
    int worstKey{};
    void block(Strings &a, Strings &b, int k, int frames, float lift) {
        for (int i = 0; i < frames; i += 64) {
            int n = std::min(frames - i, 64);
            float x[256]{}, y[256]{}, rail[64];
            std::fill_n(rail, 64, lift);
            std::memset(observed, 0, sizeof(observed));
            hits[0] = hits[1] = 0;
            a.block(x, x + 64, n, rail, x + 128, x + 192);
            b.block(y, y + 64, n, rail, y + 128, y + 192);
            active += std::abs(hits[0] - hits[1]);
            total += n;
            for (int j = 0; j < n; ++j) {
                double d = std::abs(double(observed[0][j]) - observed[1][j]);
                positive += (observed[0][j] > 0 || observed[1][j] > 0);
                different += d != 0;
                if (d > maxDf) {
                    maxDf = d;
                    worstKey = k;
                }
                for (int o : {0, 64, 128, 192}) {
                    double r = y[j + o], delta = x[j + o] - r;
                    e += r * r;
                    diff += delta * delta;
                }
            }
        }
    }
};
int main() {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    for (int rate : {44100, 48000, 96000}) {
        auto a = makeSSE(rate), b = makeAVX(rate);
        for (int test = 0; test < 4; ++test) {
            Result m;
            std::mt19937 gen(73216);
            auto random = [&]() { return float(gen() % 10001) * .0001f; };
            for (int k = 21; k <= 108; ++k) {
                a->reset();
                b->reset();
                int prior = test == 0 ? 12 : test == 1 ? 64 : test == 2 ? 256 : 10;
                for (int j = 0; j <= prior; ++j) {
                    float v = test == 3 ? 1 + 126 * random() : j == prior && test == 1 ? 1.f : 127.f;
                    float soft = test == 3 ? random() : 0.f;
                    float bright = test == 3 ? .5f + random() : test == 1 ? .5f : test == 2 ? 1.5f : 1.f;
                    a->strike(k - 21, v, soft, bright);
                    b->strike(k - 21, v, soft, bright);
                    ++m.events;
                    int delay = test == 0   ? std::lround(rate * .09)
                                : test == 1 ? 512
                                : test == 2 ? 6
                                            : int(rate * (.04 + .058 * random()));
                    if (j == prior)
                        delay = std::lround(rate * .055);
                    if (test != 3) {
                        m.block(*a, *b, k, delay, 1);
                    } else {
                        float rail = random();
                        m.block(*a, *b, k, delay / 2, rail);
                        a->dampers[k - 21].held = b->dampers[k - 21].held = false;
                        m.block(*a, *b, k, delay - delay / 2, rail);
                    }
                }
            }
            if (!std::isfinite(m.e + m.diff) || m.e <= 0)
                std::abort();
            std::printf("{\"rate\":%d,\"mode\":%d,\"events\":%llu,\"frames\":%llu,\"forceFrames\":%llu,"
                        "\"unequal\":%llu,\"retirementDiffFrames\":%llu,\"maxForceGap_N\":%.10g,\"key\":%d,"
                        "\"bankDifference_dB\":%.10g}\n",
                        rate, test, m.events, m.total, m.positive, m.different, m.active, m.maxDf, m.worstKey,
                        10 * std::log10(m.diff / m.e + 1e-30));
        }
    }
}
"""

CASES = {
    "four": (6, 44100, 51, 1.5, 3, 3087, 3087),
    "seven": (6, 48000, 53, 1.5, 6, 2160, 2183),
    "default": (6, 44100, 36, 1., 12, 3969, 3969),
    "default48": (6, 48000, 36, 1., 6, 4320, 4320),
    "cap": (6, 96000, 37, 1.5, 128, 32, 32),
    "weak": (3, 44100, 108, 7, 0, 1.5),
}
GRIDS = {"singles": 0, "work": 1, "restrikes": 2, "close": 4, "cadence": 5, "limit": 7}


def instrument(src, gradient=False):
    """Record directly after computing the new compression. Never edit a statement after an else."""
    def insert(before, after):
        nonlocal src
        if src.count(before) != 1:
            raise ValueError(f"Expected one instrumentation point: {before}")
        src = src.replace(before, after)

    insert("struct Key {", """
struct Key;
void record(Key&, float);
constexpr bool usingGradient = """ + ("true" if gradient else "false") + """;
double recordedPrediction;
int iters, stalls;
struct Key {""")
    # This observer calls Key::run on a single hammer. The grouped solver
    # in Bank::block has its own per-key trace in experiments/budget07.
    split = 'float predict()' in src
    prediction = ("const float freeCompression = predict<S, uniform>();" if split else
                  "float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;")
    insert(prediction, prediction + "\n        iters=stalls=0;\n        recordedPrediction=freeCompression;")
    if '#include "numerics/contact.h"' in src:
        if gradient:
            raise ValueError("The discrete-gradient experiment requires its original R16 source")
        insert("return solveContact(input);" if split else "const float force = solveContact(input);",
               "ContactTrace stats;\n        const float force = solveContact(input, stats);\n"
               "        iters = stats.iterations;\n        stalls = stats.stalls;" +
               ("\n        return force;" if split else ""))
    else:
        insert("++it) {", "++it) {\n                ++iters;")
        if not gradient:
            newton = "float candidate = force + residual / slope;"
            insert(newton, newton + "\n                stalls += candidate == force;")
    commit = "compression = xh - sum(y) - bShape * bx;"
    insert(commit, commit + "\n            record(*this, push);")
    return src


def midpoint_root(row):
    """Independent bisection of the clipped scalar contact equation in double precision."""
    a, free, c, dt, k, power, eta = (float(row[t]) for t in ("x0", "xf", "c", "dt", "K", "p", "eta"))
    surface = float(row.get("surface", 0.))
    if not all(math.isfinite(x) for x in (a, free, c, dt, k, power, eta, surface)):
        raise ValueError("Non-finite solver input")
    if min(c, dt, k, power) <= 0 or min(eta, surface) < 0:
        raise ValueError("Invalid contact coefficients")
    if free + a <= 0:
        return 0.
    lo, hi = 0., 950.
    for _ in range(60):
        f = .5 * (lo + hi)
        y = free - c * f
        mm = max(0., 500 * (y + a))
        spring = k * mm**power
        drag = surface * mm * .010 / (mm + .010)**2
        damp = min(1.9, max(.18, 1. + eta * (y - a) / dt))
        if f < spring * damp + drag * (y - a) / dt:
            lo = f
        else:
            hi = f
    return .5 * (lo + hi)


def trace(path, gradient=False):
    with path.open(newline="") as f:
        rows = [{k: float(v) for k, v in r.items()} for r in csv.DictReader(f)]
    if not rows or not all(math.isfinite(v) for r in rows for v in r.values()):
        raise ValueError("Invalid trace")
    for i, r in enumerate(rows):
        if r["i"] != i or not 0 <= r["F"] <= 950:
            raise ValueError("Misordered samples or invalid force")
    worst = max(r["res"] for r in rows)
    result = {"frames": len(rows), "max_residual_N": worst, "final_work_J": rows[-1]["w"],
              "peak_N": max(r["F"] for r in rows), "stalls": sum(int(r["stalled"]) for r in rows)}
    if not gradient:
        errors = [abs(r["F"] - midpoint_root(r)) for r in rows]
        i = errors.index(max(errors))
        result.update(max_root_error_N=errors[i], worst_sample=i, force_N=rows[i]["F"],
                      root_N=midpoint_root(rows[i]))
    return result


def build(source, include, location, wide, gradient, reference, paired):
    directory = location / ("avx" if wide else "sse")
    directory.mkdir(parents=True, exist_ok=True)
    src = source.read_text(encoding="utf-8")
    (directory / "observed.cpp").write_text(instrument(src, gradient), encoding="utf-8")
    # The original R16 single-file checkout is still supported via --source.
    # Copy internal headers alongside the instrumented TU, without connecting
    # benchmark-only state or compiler options to the production model.
    driver = string_probe.observer(DRIVER, src)
    rk4 = string_probe.observer(REFERENCE, src)
    headers = string_probe.prepare(include, directory)
    (directory / "headers.json").write_text(json.dumps(headers, indent=2), encoding="utf-8")
    (directory / "probe.cpp").write_text(driver, encoding="utf-8")
    text = """cmake_minimum_required(VERSION 3.24)
project(r16 LANGUAGES CXX)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded")
add_executable(probe probe.cpp)
target_compile_features(probe PRIVATE cxx_std_20)
target_compile_options(probe PRIVATE /W4 /utf-8 /permissive- /fp:precise)
target_compile_definitions(probe PRIVATE NOMINMAX WIN32_LEAN_AND_MEAN)
"""
    if paired:
        load = "            load += push * contactGain;"
        if src.count(load) != 1:
            raise ValueError("Expected one bridge injection")
        tapped = "void tap(int,float);\n" + src.replace(load, "            ::tap(lanes == 8, push);\n" + load)
        (directory / "tapped.cpp").write_text(tapped, encoding="utf-8")
        (directory / "paired.cpp").write_text(PAIRED, encoding="utf-8")
        text += """add_library(tapped_wide OBJECT tapped.cpp)
add_executable(paired paired.cpp tapped.cpp $<TARGET_OBJECTS:tapped_wide>)
foreach(t IN ITEMS paired tapped_wide)
  target_compile_features(${t} PRIVATE cxx_std_20)
  target_compile_options(${t} PRIVATE /W4 /utf-8 /permissive- /fp:precise)
endforeach()
target_compile_definitions(tapped_wide PRIVATE ATELIER_WIDE)
target_compile_options(tapped_wide PRIVATE /arch:AVX2)
"""
    if reference:
        shutil.copyfile(source, directory / "strings.cpp")
        (directory / "reference.cpp").write_text(rk4, encoding="utf-8")
        text += """add_executable(reference reference.cpp)
target_compile_features(reference PRIVATE cxx_std_20)
target_compile_options(reference PRIVATE /W4 /utf-8 /permissive- /fp:precise)
"""
    if wide:
        text += """target_compile_options(probe PRIVATE /arch:AVX2)
target_compile_definitions(probe PRIVATE ATELIER_WIDE)
"""
    (directory / "CMakeLists.txt").write_text(text, encoding="utf-8")
    subprocess.run(["cmake", "-S", ".", "-B", "build", "-A", "x64"], check=True, cwd=directory)
    subprocess.run(["cmake", "--build", "build", "--config", "Release", "-j", "1"], check=True, cwd=directory)
    return directory / "build/Release/probe.exe"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, default=ROOT / "engine/physics/strings.cpp")
    p.add_argument("--include-dir", type=Path, help="Directory containing the matching strings.h")
    p.add_argument("--out", type=Path, default=ROOT / "build-rd-contactsolver/probe")
    p.add_argument("--avx", action="store_true", help="Require an AVX2 machine. Default SSE.")
    p.add_argument("--gradient", action="store_true", help="Use only for the secant and both experiments")
    p.add_argument("--grid", choices=GRIDS, nargs="+", default=[])
    p.add_argument("--rates", type=int, nargs="+", default=[44100, 48000, 96000])
    p.add_argument("--reference", action="store_true", help="Also compute the independent RK4 reference")
    p.add_argument("--paired", action="store_true", help="Compare every SSE and AVX2 force on an AVX2 CPU")
    p.add_argument("--check", action="store_true", help="Fail on the R16 scalar residual regression")
    args = p.parse_args()
    if any(not 44100 <= r <= 96000 for r in args.rates):
        p.error("Unsupported sample rate")
    include = args.include_dir or args.source.parent
    exe = build(args.source, include, args.out, args.avx, args.gradient, args.reference, args.paired)
    work = exe.parents[2]

    def run(path, values):
        with path.open("wb") as stream:
            subprocess.run([str(exe), *map(str, values)], stdout=stream, check=True)

    report = {}
    for name, case in CASES.items():
        path = work / f"{name}.csv"
        run(path, case)
        report[name] = trace(path, args.gradient)
    output = json.dumps(report, indent=2, allow_nan=False)
    (work / "trace.json").write_text(output + "\n", encoding="utf-8")
    print(output)
    if args.paired:
        proc = subprocess.run([str(exe.with_name("paired.exe"))], capture_output=True, text=True, check=True)
        rows = [json.loads(row) for row in proc.stdout.splitlines()]
        if len(rows) != 12:
            raise ValueError("Incomplete paired simulation")
        (work / "paired.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        print("Unequal force samples:", sum(row["unequal"] for row in rows))
    if args.reference:
        with (work / "reference.csv").open("wb") as stream:
            subprocess.run([str(exe.with_name("reference.exe"))], stdout=stream, check=True)
    for grid in args.grid:
        for rate in args.rates:
            run(work / f"{grid}-{rate}.csv", [GRIDS[grid], rate])
    if args.check and any(r["max_residual_N"] > .001 for r in report.values()):
        raise SystemExit("R16 contact force residual above 1 mN in at least one trace")


if __name__ == "__main__":
    main()

