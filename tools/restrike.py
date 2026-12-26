"""Probe repeated-note contact inside a local MSVC x64 build.

Run from an x64 developer prompt. No scores, external recordings or audio devices.
The compiled probe lives beside its CSVs and does not change the source tree.
"""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import string_probe

# Read force at its source. BridgeField.contact is attenuated and can be zero
# even during a perfectly valid high-register collision.
DRIVER = r"""
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <array>
#include <immintrin.h>
struct Probe {
    int sample = 0, first = -1, last = -1, late = 0, hits = 0;
    double peak = 0, impulse = 0, lateImpulse = 0;
    bool pushing = false;
    void observe(float force, float dt) {
        if (force > 0) {
            if (first < 0)
                first = sample;
            last = sample;
            peak = std::max(peak, double(force));
            impulse += force * dt;
            if (sample >= int(.025f / dt)) {
                late++;
                lateImpulse += force * dt;
            }
            if (!pushing)
                hits++;
        }
        pushing = force > 0;
        sample++;
    }
} obs;
#include "observed.cpp"
using namespace piano::physics;
BridgeField field;
struct Samples {
    float l[4096]{}, r[4096]{}, low[4096]{}, hi[4096]{};
};
void run(Key &k, int n, float rail, Samples *out = nullptr) {
    float lift[64], d[4 * 64]{};
    std::fill_n(lift, 64, rail);
    if (out && n > 4096)
        std::abort();
    for (int i = 0; i < n; i += 64) {
        if (!k.life)
            break;
        int span = std::min(n - i, 64);
        float *l = out ? out->l + i : d, *r = out ? out->r + i : d + 64;
        float *b = out ? out->low + i : d + 128, *h = out ? out->hi + i : d + 192;
        std::fill_n(field.contact.data(), 64, 0.f);
        if (k.strings == 1)
            k.run<1>(l, r, span, lift, b, h, field);
        else if (k.strings == 2)
            k.run<2>(l, r, span, lift, b, h, field);
        else
            k.run<3>(l, r, span, lift, b, h, field);
    }
}
struct Diff {
    double diff = 0, ref = 0, changed = 0;
    void add(float a, float b) {
        diff += double(a - b) * (a - b);
        ref += double(a) * a;
        changed += double(b) * b;
    }
};
void compare(Samples &before, Samples &after, int begin, int end) {
    Diff full, hp;
    for (int i = begin; i < end; ++i) {
        auto add = [&](float *a, float *b) {
            full.add(a[i], b[i]);
            if (i >= 1)
                hp.add(a[i] - a[i - 1], b[i] - b[i - 1]);
        };
        add(before.l, after.l);
        add(before.r, after.r);
    }
    std::printf(",%.9g,%.9g,%.9g,%.9g,%.9g,%.9g", full.ref, full.changed, full.diff, hp.ref, hp.changed,
                hp.diff);
}
int main(int argc, char **argv) {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    int rate = std::atoi(argv[1]), phases = std::atoi(argv[2]), mode = std::atoi(argv[3]);
    std::printf("k,v1,v2,rail,soft,phase,interval,speed,x0,first,last,hits,peak,impulse,lateImpulse,frames,"
                "finalvh,compression,loss1,loss2");
    for (auto prefix : {"colour", "sound"})
        for (auto band : {"", "_diff1"})
            for (auto m : {"ref", "test", "err"})
                std::printf(",%s%s_%s", prefix, band, m);
    std::puts("");
    for (int k = 21; k <= 108; ++k) {
        Damper damper;
        Key initial;
        initial.damperState = &damper;
        initial.init(k, float(rate));
        for (float rail : {1.f, .5f, 0.f}) {
            if (k >= 89 && rail < 1)
                continue;
            for (int v1 : {127, 40, 80}) {
                Key current = initial;
                current.strike(float(v1), 0, 1);
                int time = std::lround(.040 * rate);
                run(current, time, rail);
                damper.held = false;
                for (int p = 0; p < phases; ++p) {
                    int next = std::lround(rate * (.082 + p / (phases * fundamental(k))));
                    run(current, next - time, rail);
                    time = next;
                    Damper copy = damper;
                    for (int v2 : {1, 24, 48, 80, 127})
                        for (float soft : {0.f, 1.f}) {
                            if (soft && v2 != 1 && v2 != 80)
                                continue;
                            if (v1 != 127 && (v2 == 1 || v2 == 24 || soft))
                                continue;
                            Key struck = current;
                            float speed = struck.strike(float(v2), soft, 1);
                            float x0 = struck.xh, loss = struck.extraLoss;
                            // Remove the new impulse, axial transient and changed
                            // loss while preserving any change in transmission.
                            Key blank = struck;
                            blank.contact = 0;
                            blank.axial = current.axial;
                            blank.extraLoss = current.extraLoss;
                            Key old = current;
                            old.liftFromKey = 1;
                            old.pedalLoss = old.slideLoss = 0;
                            old.contact = 0;
                            Samples original{}, muted{}, played{};
                            int span = std::lround(.024 * rate);
                            // The extended run checks force only. Its colour
                            // columns are placeholders, not acoustic data.
                            if (mode == 0) {
                                run(old, span, rail, &original);
                                run(blank, span, rail, &muted);
                            }
                            obs = {};
                            if (mode != 0)
                                struck.contact = int(.070f / struck.dt);
                            run(struck, span, rail, &played);
                            if (struck.contact)
                                run(struck, struck.contact, rail);
                            std::printf(
                                "%d,%d,%d,%.1f,%.1f,%d,%d,%g,%.9g,%d,%d,%d,%.9g,%.9g,%.9g,%d,%g,%g,%g,%g", k,
                                v1, v2, rail, soft, p, time, speed, x0, obs.first, obs.last, obs.hits,
                                obs.peak, obs.impulse, obs.lateImpulse, obs.sample, struck.vh,
                                struck.compression, current.extraLoss, loss);
                            compare(original, muted, 0, span);
                            compare(original, played, 0, span);
                            std::puts("");
                            damper = copy;
                        }
                }
            }
        }
    }
    return 0;
}
"""
DENSE = r"""
#define main old_main
#include "probe.cpp"
#undef main
#include <random>
// Transverse modes only. Nominal omega removes the normalization in
// the collocated shape, leaving mass times the polarization share.
double modal(Key &key) {
    double energy = 0;
    auto sq = [](double x) { return x * x; };
    for (int i = 0; i < key.count; ++i) {
        Group &z = key.g[i];
        for (int j = 0; j < lanes; ++j) {
            int n = i * lanes + j + 1;
            double imp = lane(z.impulse, j);
            if (imp == 0)
                continue;
            double omega = 2. * pi * partial(fundamental(key.midi), stiffness(key.midi), n);
            double scale = key.dt * omega / imp;
            for (int w = 0; w < key.strings; ++w)
                energy += scale * lane(z.shape, j) * (sq(lane(z.x[w], j)) + sq(lane(z.v[w], j)));
            energy += scale * lane(z.hProjection, j) * (sq(lane(z.hx, j)) + sq(lane(z.hv, j)));
            if (n == 1)
                energy += scale * key.bShape * (sq(key.bx) + sq(key.bv));
        }
    }
    return .5 * energy;
}
double hammer(Key &k) {
    double delta = std::max(0.f, k.compression);
    return .5 * k.mass * k.vh * k.vh +
           k.stiffnessN * std::pow(1000. * delta, k.power) * delta / (k.power + 1);
}
int main(int argc, char **argv) {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    std::mt19937 gen(70261);
    std::printf("rate,k,i,rail,soft,brightness,interval,v1,v2,limit,first,last,peak,lateImpulse,hits,old,"
                "launch,modal25,hammer25,modalEnd,hammerEnd,finalvh,compression\n");
    for (int rate : {44100, 48000, 96000}) {
        for (int k = 21; k <= 108; ++k) {
            Damper damper;
            Key initial;
            initial.damperState = &damper;
            initial.init(k, float(rate));
            for (int i = 0; i < (k <= 40 ? 240 : 24); ++i) {
                float rail = (gen() % 128) / 127.f;
                if (i % 3 == 0)
                    rail = 1.f;
                float soft = (gen() % 128) / 127.f;
                float brightness = .5f + (gen() % 101) * .01f;
                Key state = initial;
                int v1 = i % 3 ? 127 : 1 + gen() % 127;
                int v2 = i % 4 ? 1 + gen() % 35 : 1 + gen() % 127;
                // Repeat one to three attacks at the same velocity before
                // the target strike. Each has an independent release time.
                int interval = 0;
                for (int j = 0; j < 1 + i % 3; ++j) {
                    interval = int(rate * (.045 + (gen() % 500) * .001));
                    int gate = interval * (2 + (gen() % 7)) / 10;
                    state.strike(float(v1), 0, brightness);
                    run(state, gate, rail);
                    damper.held = false;
                    run(state, interval - gate, rail);
                }
                state.strike(float(v2), soft, brightness);
                double old = modal(state), launch = hammer(state);
                int limit = state.contact;
                if (limit < int(.025f / state.dt) || limit > int(.1f / state.dt))
                    std::abort();
                state.contact = int(.1f / state.dt);
                obs = {};
                run(state, int(.025f / state.dt), rail);
                double m25 = modal(state), h25 = hammer(state);
                run(state, limit - int(.025f / state.dt), rail);
                double endModal = modal(state), endHammer = hammer(state);
                run(state, int(.1f / state.dt) - limit, rail);
                std::printf("%d,%d,%d,%g,%g,%g,%d,%d,%d,%d,%d,%d,%.8g,%.8g,%d,%.8g,%.8g,%.8g,%.8g,%.8g,%.8g,%"
                            ".8g,%.8g\n",
                            rate, k, i, rail, soft, brightness, interval, v1, v2, limit, obs.first, obs.last,
                            obs.peak, obs.lateImpulse, obs.hits, old, launch, m25, h25, endModal, endHammer,
                            state.vh, state.compression);
            }
        }
    }
}
"""


EDGES = r"""
#define main old_main
#include "probe.cpp"
#undef main
int main(int argc, char **argv) {
    const bool softLimit = std::atoi(argv[1]) != 0;
    _mm_setcsr(_mm_getcsr() | 0x8040);
    std::puts("rate,k,v1,v2,phase,soft,brightness,first,last,limit,peak,hits,lateImpulse");
    for (int rate : {44100, 48000, 96000})
        for (int k = 21; k <= (softLimit ? 108 : 40); ++k) {
            if (!softLimit && rate != 48000)
                continue;
            Damper damper;
            Key initial;
            initial.damperState = &damper;
            initial.init(k, float(rate));
            for (int v1 : {40, 72, 96, 127})
                for (float brightness : {.5f, 1.5f}) {
                    if (softLimit && brightness > .5f)
                        continue;
                    Key old = initial;
                    old.strike(float(v1), 0, brightness);
                    run(old, rate / 25, 1);
                    damper.held = false;
                    int time = rate / 25;
                    for (int p = 0; p < 64; ++p) {
                        int next = std::lround(rate * (.082 + p / (64 * fundamental(k))));
                        run(old, next - time, 1);
                        time = next;
                        for (int v2 : {1, 8, 24, 40, 80, 127})
                            for (float soft : {0.f, 1.f}) {
                                if (softLimit && (v2 > 8 || soft == 0))
                                    continue;
                                Key struck = old;
                                struck.strike(float(v2), soft, brightness);
                                int limit = struck.contact;
                                struck.contact = int(.1f / struck.dt);
                                obs = {};
                                while (struck.contact && struck.life)
                                    run(struck, std::min(64, struck.contact), 1);
                                std::printf("%d,%d,%d,%d,%d,%g,%g,%d,%d,%d,%g,%d,%g\n", rate, k, v1, v2, p,
                                            soft, brightness, obs.first, obs.last, limit, obs.peak, obs.hits,
                                            obs.lateImpulse);
                                damper.held = false;
                            }
                    }
                }
        }
}
"""


WEIGHTS = r"""
#define main old_main
#include "probe.cpp"
#undef main
double sq(double v) { return v * v; }
struct Total {
    double ref = 0, est[2]{}, err[2]{}, share[2]{};
    int count = 0;
};
int main() {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    int rate = 48000;
    Total table[4][4];
    for (int k = 29; k <= 108; ++k) {
        Damper damper;
        Key init;
        init.damperState = &damper;
        init.init(k, float(rate));
        for (int v1 : {40, 127}) {
            Key old = init;
            old.strike(float(v1), 0, 1);
            run(old, 1920, 1);
            int time = 1920;
            damper.held = false;
            for (int p = 0; p < 8; ++p) {
                int next = std::lround(rate * (.082 + p / (8 * fundamental(k))));
                run(old, next - time, 1);
                time = next;
                for (int v2 : {1, 32, 76, 127})
                    for (int j = 0; j < 4; ++j) {
                        constexpr int cc[] = {0, 64, 96, 127};
                        Key struck = old;
                        struck.strike(float(v2), cc[j] / 127.f, 1);
                        // Find the final positive force sample first. Until that
                        // sample the dampers and the decay law are identical
                        // for the struck and unforced transverse coordinates.
                        Key free = struck, trace = struck;
                        free.contact = 0;
                        obs = {};
                        while (trace.contact && trace.life)
                            run(trace, std::min(trace.contact, 64), 1);
                        int n = obs.last + 1;
                        if (n < 1)
                            return 2;
                        run(struck, n, 1);
                        run(free, n, 1);
                        damper.held = false;
                        // No response estimate exists for identical settings.
                        if (!struck.tracking)
                            continue;
                        auto &total = table[struck.strings][j];
                        for (int i = 0; i < struck.count; ++i)
                            for (int l = 0; l < lanes; ++l) {
                                auto &a = struck.g[i], &b = free.g[i];
                                if (lane(a.contactBand, l) <= 0)
                                    continue;
                                double w = std::abs(lane(a.shape, l)), u = std::abs(lane(a.hProjection, l));
                                // Squared norm of the actual added motion, weighted
                                // by the absolute collocated projections.
                                double value = u * (sq(lane(a.hx, l) - lane(b.hx, l)) +
                                                    sq(lane(a.hv, l) - lane(b.hv, l)));
                                for (int t = 0; t < struck.strings; ++t)
                                    value += w * (sq(lane(a.x[t], l) - lane(b.x[t], l)) +
                                                  sq(lane(a.v[t], l) - lane(b.v[t], l)));
                                // Apply both hypotheses to exactly the same response.
                                double pulse = sq(lane(a.pulseX, l)) + sq(lane(a.pulseV, l));
                                double retained = lane(a.residual, l);
                                if (value + retained < 1.e-24)
                                    continue;
                                total.ref += value;
                                total.count++;
                                for (int t = 0; t < 2; ++t) {
                                    double e = (w * (t ? struck.projectionNorm : struck.strings) + u) * pulse;
                                    total.est[t] += e;
                                    total.err[t] += std::abs(e - value);
                                    total.share[t] += std::abs(e / (retained + e + 1.e-28) -
                                                               value / (retained + value + 1.e-28));
                                }
                            }
                    }
            }
        }
    }
    std::puts("strings,cc,n,ref,S_sum,P_sum,S_err,P_err,S_share,P_share");
    for (int S : {2, 3})
        for (int j = 0; j < 4; ++j) {
            auto &t = table[S][j];
            constexpr int cc[] = {0, 64, 96, 127};
            if (!t.count || !(t.ref > 0))
                return 3;
            std::printf("%d,%d,%d,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g\n", S, cc[j], t.count, t.ref, t.est[0],
                        t.est[1], t.err[0], t.err[1], t.share[0] / t.count, t.share[1] / t.count);
        }
}
"""


def instrument(source):
    markers = ["vh -= dt * force / mass;", "vh -= dt * force / felt.mass;"]
    if sum(source.count(marker) for marker in markers) != 1:
        raise ValueError("Expected one hammer momentum update")
    marker = next(marker for marker in markers if marker in source)
    return source.replace(marker, "obs.observe(force, dt);\n        " + marker)


def summarize(rows, rate):
    if rate <= 0 or not rows:
        raise ValueError("Invalid rate or empty grid")
    for r in rows:
        first, last = int(r["first"]), int(r["last"])
        if not (-1 <= first <= last and (first == -1) == (last == -1)):
            raise ValueError("Inconsistent contact interval")
        if any(not math.isfinite(float(v)) for v in r.values()):
            raise ValueError("Non-finite measurement")
    first = [int(r["first"]) for r in rows if int(r["first"]) >= 0]
    last = [int(r["last"]) for r in rows if int(r["last"]) >= 0]
    if not first or len(first) != len(last):
        raise ValueError("Missing or inconsistent contact times")
    return {
        "n": len(rows),
        "miss": len(rows) - len(first),
        "first_positive_after_initial_frame": sum(x > 0 for x in first),
        "first_max_ms": 1000 * max(first) / rate,
        "last_max_ms": 1000 * max(last) / rate,
        "late_impulse_cases": sum(float(r["lateImpulse"]) > 0 for r in rows),
        "still_compressed": sum(float(r["compression"]) > 0 for r in rows),
        "still_ascending": sum(float(r["finalvh"]) > 0 for r in rows),
        "peak_force_N": max(float(r["peak"]) for r in rows),
    }


def dense_summary(rows):
    if not rows or any(not math.isfinite(float(v)) for r in rows for v in r.values()):
        raise ValueError("Incomplete or non-finite stress data")
    ratios = [(float(r["modalEnd"]) + float(r["hammerEnd"])) /
              (float(r["old"]) + float(r["launch"])) for r in rows]
    return {
        "energy_ratio_above_one": sum(x > 1 for x in ratios),
        "max_energy_ratio": max(ratios),
        "n": len(rows),
        "no_impulse": sum(int(r["first"]) < 0 for r in rows),
        "first_max_ms": max(1000 * int(r["first"]) / int(r["rate"]) for r in rows),
        "beyond_25ms": sum(float(r["lateImpulse"]) > 0 for r in rows),
        "beyond_candidate": sum(int(r["last"]) >= int(r["limit"]) for r in rows),
        "last_max_ms": max(1000 * int(r["last"]) / int(r["rate"]) for r in rows),
    }


def weight_summary(rows):
    out = {}
    for row in rows:
        key = f"{row['strings']}/{row['cc']}"
        reference = float(row["ref"])
        if key in out or reference <= 0 or any(not math.isfinite(float(x)) for x in row.values()):
            raise ValueError("Invalid or duplicate weight condition")
        out[key] = {
            "modes": int(row["n"]),
            "live50_abs_error_over_sum": float(row["S_err"]) / reference,
            "project_abs_error_over_sum": float(row["P_err"]) / reference,
            "live50_weight_mae": float(row["S_share"]),
            "project_weight_mae": float(row["P_share"]),
        }
    return out


def compare(normal, extended):
    if not normal:
        raise ValueError("No paired measurements")
    ids = ("k", "v1", "v2", "rail", "soft", "phase", "interval")
    for a, b in zip(normal, extended, strict=True):
        if any(a[key] != b[key] for key in ids):
            raise ValueError("Conditions differ")
    return {
        "different_impulses": sum(float(a["impulse"]) != float(b["impulse"]) for a, b in zip(normal, extended)),
        "maximum_absolute_delta_Ns": max(
            abs(float(a["impulse"]) - float(b["impulse"])) for a, b in zip(normal, extended)
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="strings.cpp or a candidate copy")
    parser.add_argument("output", type=Path, help="new scratch directory")
    parser.add_argument("--include", type=Path, help="directory containing strings.h")
    parser.add_argument("--rates", type=int, nargs="+", default=[48000], choices=[44100, 48000, 96000])
    parser.add_argument("--phases", type=int, default=16)
    parser.add_argument("--dense", action="store_true", help="also run the three-rate random stress test")
    parser.add_argument("--edges", action="store_true", help="also scan 64 phases at extreme brightness")
    parser.add_argument("--weights", action="store_true",
                        help="also compare unison energy estimates in the live or project candidate")
    args = parser.parse_args()
    if not 1 <= args.phases <= 256:
        parser.error("phases must be between 1 and 256")
    source = args.source.resolve(strict=True)
    include = (args.include or source.parent).resolve(strict=True)
    code = source.read_text(encoding="utf-8")
    if args.weights and not all(token in code for token in ("pulseX", "pulseV", "tracking", "residual")):
        parser.error("--weights requires the live or project pulse estimator")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    (out / "observed.cpp").write_text(instrument(code), encoding="utf-8")
    report = {
        "headers": string_probe.prepare(include, out),
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "header_sha256": hashlib.sha256((include / "strings.h").read_bytes()).hexdigest(),
        "phases": args.phases,
        "rates": {},
    }

    def compile_probe(name, text):
        (out / (name + ".cpp")).write_text(string_probe.observer(text, code), encoding="utf-8")
        subprocess.run(
            ["cl", "/nologo", "/std:c++20", "/MT", "/EHsc", "/O2", "/fp:precise",
             "/arch:AVX2", "/DATELIER_WIDE", "/DNOMINMAX", "/utf-8", name + ".cpp"],
            cwd=out, check=True,
        )

    def run(name, file, *argv):
        with (out / file).open("wb") as stream:
            subprocess.run([out / (name + ".exe"), *map(str, argv)], cwd=out, stdout=stream, check=True)
        with (out / file).open(encoding="ascii", newline="") as stream:
            return list(csv.DictReader(stream))

    compile_probe("probe", DRIVER)
    for rate in args.rates:
        normal = run("probe", f"{rate}.csv", rate, args.phases, 0)
        extended = run("probe", f"{rate}_70ms.csv", rate, args.phases, 1)
        if len(normal) != args.phases * (68 * 3 + 20) * 13:
            raise ValueError("Incomplete phase grid")
        report["rates"][rate] = {
            "normal": summarize(normal, rate),
            "extended": summarize(extended, rate),
            "comparison": compare(normal, extended),
        }
        del normal, extended
    if args.dense:
        compile_probe("dense", DENSE)
        random_rows = run("dense", "dense.csv")
        if len(random_rows) != 19296:
            raise ValueError("Incomplete stress grid")
        report["dense"] = dense_summary(random_rows)
    if args.edges:
        compile_probe("edges", EDGES)
        for mode, name, count in ((0, "bass", 122880), (1, "soft_limit", 135168)):
            rows = run("edges", name + ".csv", mode)
            if len(rows) != count:
                raise ValueError("Incomplete edge grid")
            report[name] = {
                "n": count,
                "no_impulse": sum(int(r["first"]) < 0 for r in rows),
                "first_beyond_limit": sum(int(r["first"]) >= int(r["limit"]) for r in rows),
                "any_beyond_limit": sum(int(r["last"]) >= int(r["limit"]) for r in rows),
                "max_last_ms": max(1000 * int(r["last"]) / int(r["rate"]) for r in rows),
            }
            del rows
    if args.weights:
        compile_probe("weights", WEIGHTS)
        rows = run("weights", "weights.csv")
        if len(rows) != 8:
            raise ValueError("Incomplete soft-pedal grid")
        report["projection_energy"] = weight_summary(rows)
    result = json.dumps(report, allow_nan=False, indent=2)
    print(result)
    (out / "report.json").write_text(result + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
