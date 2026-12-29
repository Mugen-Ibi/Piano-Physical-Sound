// Numerics and preparation checks on the actual engine components. No
// score parser, rendering, audio device or analysis interposer required.
#include "numerics/contact.h"
#include "parameters/coupling.h"
#include "parameters/felt.h"
#include "parameters/projection.h"
#include "parameters/touch.h"
#include "physics/action.h"
#include "physics/pedal.h"
#include "physics/receivers.h"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>

namespace {
using namespace piano::physics;

void require(bool pass, const char *what, int key = 0, int index = 0) {
    if (!pass) {
        std::fprintf(stderr, "%s (key=%d index=%d)\n", what, key, index);
        std::exit(1);
    }
}

// Independent double-precision inversion. No Newton derivative, warm
// starts, or knowledge of the production stopping rule.
double bisect(const Contact &c) {
    double a = 0, b = 950;
    for (int i = 0; i < 62; ++i) {
        const double f = (a + b) / 2;
        const double next = c.freeCompression - c.compliance * f;
        const double mm = std::max(0., 500 * (next + c.compression));
        const double ratio = std::clamp(1 + c.hysteresis * (next - c.compression) / c.dt, .18, 1.9);
        if (c.stiffnessN * std::pow(mm, c.power) * ratio < f)
            b = f;
        else
            a = f;
    }
    return (a + b) / 2;
}

void contact() {
    Contact c{.000707095954567194f, .00033489614725112915f, 1.7548464938954567e-6f,
              1.f / 44100, 3007.3583984375f, 2.591379165649414f, .12f};
    // R16. A rounded Newton step at a bracket endpoint used to move
    // the load away from this root by more than 48 N on a restrike.
    require(std::abs(solveContact(c) - bisect(c)) < 2.e-5, "endpoint rounding");
    c.freeCompression = -.001f;
    require(solveContact(c) == 0, "unilateral contact");
    c.freeCompression = .01f;
    require(solveContact(c) == 950, "saturation");
    for (float power : {1.f, 1.24f, 2.35f, 3.05f})
        for (float K : {45.f, 300.f, 1700.f})
            for (float eta : {0.f, .03f, .12f})
                for (float speed : {-3.f, 0.f, 4.f})
                    for (float x : {0.f, .0001f, .0003f, .0006f}) {
                        Contact q{x + speed * c.dt, x, .35e-6f, c.dt, K, power, eta};
                        ContactTrace stats{99, 99};
                        const float f = solveContact(q, stats);
                        require(f == solveContact(q), "trace transparency");
                        require(stats.iterations >= 0 && stats.iterations <= 7 && stats.stalls >= 0 &&
                                    stats.stalls <= stats.iterations, "iteration bound");
                        require(f >= 0 && f <= 950, "force bounds");
                        require(std::abs(f - bisect(q)) <= 5.e-5 + 1.e-6 * f, "contact root");
                    }
}

void calibration() {
    float previous = 0;
    for (int k = 21; k <= 108; ++k) {
        const Scale s = scaleAt(k);
        const Regulation r(k);
        require(s.f > previous && s.b > 0 && s.length > 0 && s.tension > 0 &&
                    s.modalMass() > 0 && s.point > 0 && s.point < 1, "geometry", k);
        previous = s.f;
        const double density = 2. * s.modalMass() / s.length;
        const double check = std::sqrt(s.tension * (1. + s.b) / density) / (2. * s.length);
        require(std::abs(check / s.f - 1) < 2.e-7, "linear mass density", k);
        const auto hammer = hammerDesign(k, s.t, s.f);
        const auto table = hammerSpeeds(k);
        require(table[0] == 0, "silent launch", k);
        for (int v = 1; v <= 127; ++v) {
            require(table[v] > table[v - 1], "launch table", k, v);
            for (float soft : {0.f, .5f, 1.f}) {
                const float pressure = launchPressure(float(v));
                const float speed = launchSpeed(table, float(v), soft, pressure);
                const auto config = voicing(k, float(v), .5f, soft, speed, hammer.power, hammer.periodRatio);
                require(speed > 0 && speed <= table[v] && config.tint > -1 &&
                        config.brightness >= .5f && config.brightness <= 1, "touch", k, v);
                const float K = hammer.stiffness(float(v), speed, config.brightness, pressure, soft, k);
                require(std::isfinite(K) && K > 0, "felt stiffness", k, v);
            }
        }
        float last = 0;
        for (int n = 1; n <= 96; ++n) {
            const float fn = partial(s.f, s.b, n);
            if (fn > 16000)
                break;
            require(fn > last && (n == 1 ? fn == s.f : fn > n * s.f), "dispersion", k, n);
            last = fn;
            const auto p = partition(r, n, fn);
            const auto loss = lossRates(r, s, p, n, fn);
            const auto pair = lateralPair(r, n, fn);
            require(p.beta >= 0 && p.beta < 1 && pair.fraction >= 0 && pair.fraction < 1 &&
                    (n == 1 || pair.fraction == 0), "polarization", k, n);
            require(loss.transfer > 0 && loss.transfer <= 1 && loss.wire > 0 &&
                    loss.lateral > 0 && loss.bridge >= 0, "passive decay", k, n);
            if (pair.fraction != 0)
                require(loss.lateral - .95f * r.upperTreble > 0, "secondary loss", k, n);
            const auto v = projectPressure(s, r, n, fn, p.beta, loss.transfer);
            require(std::isfinite(v.pickup) && std::isfinite(v.side) && v.bridgeRatio > 0,
                    "finite projection", k, n);
            if (n <= 4) {
                for (float rate : {44100.f, 48000.f, 96000.f}) {
                    const float lambda = loss.wire + loss.bridge;
                    const auto local = localMode(r, n, fn, lambda, 1 / rate);
                    const double radius = std::hypot(double(local.c), double(local.s));
                    require(local.fraction >= 0 && local.fraction <= 1 &&
                            ((k <= 55) == (local.fraction == 0)), "local readout", k, n);
                    require(radius < 1 && local.drive > 0 && local.drive < 1, "local decay", k, n);
                    // In the frame of a co-rotating, decaying unison the
                    // homogeneous part and injected fraction must sum to one.
                    require(std::abs(radius * std::exp(double(lambda) / rate) + local.drive - 1) < 3.e-7,
                            "local buildup normalization", k, n);
                }
            }
        }
    }
}

void hardware() {
    Pedals pedal;
    std::array<Damper, 88> keys{};
    keys[12].held = true;
    pedal.sostenuto(1, keys);
    keys[12].held = false;
    keys[22].held = true;
    pedal.sostenuto(.8f, keys);
    require(keys[12].raised() && !keys[22].latched, "sostenuto rising edge");
    pedal.sostenuto(0, keys);
    require(!keys[12].raised() && keys[22].raised(), "sostenuto release");
    for (float rate : {44100.f, 48000.f, 88200.f, 96000.f}) {
        float dt = 1 / rate;
        for (float target : {.46f, 1.f, .2f, 0.f}) {
            pedal.pedal = target;
            float lift[64], mechanism[64];
            for (int i = 0; i < 160; ++i) {
                const float prev = pedal.railDepth;
                pedal.advance(64, dt, lift, mechanism);
                require((pedal.railDepth - prev) * (target - prev) >= 0, "rail direction");
                for (int f = 0; f < 64; ++f)
                    require(lift[f] >= 0 && lift[f] <= 1 && mechanism[f] >= 0, "rail range");
            }
            require(pedal.railDepth == target && pedal.railSpeed == 0 && mechanism[63] == 0, "rail settled");
        }
        const float loss = damperLoss(48, dt);
        float normal = 0, slide = 0;
        for (int i = 0; i < 4096; ++i)
            updateFoot(.5f, loss, 1, 1, dt, normal, slide);
        require(normal > slide && slide > 0, "grazing contact");
        for (int i = 0; i < 4096; ++i)
            updateFoot(0, loss, 1, 1, dt, normal, slide);
        require(std::abs(normal - slide) < loss * .0001f, "seated contact");
        for (int i = 0; i < 4096; ++i)
            updateFoot(1, loss, 1, 1, dt, normal, slide);
        require(normal == 0 && slide == 0, "lifted damper");
    }
}

void receivers() {
    constexpr int n = BridgeField::frames;
    std::array<Damper, 88> keys{};
    BridgeField field;
    float sym[n]{}, bass[n]{}, lift[n]{};
    Receivers bank(48000, 1.f / 48000);
    keys[48].held = true;
    field.local[48][0] = field.common[0] = 1;
    field.contrast[0] = -1;
    bank.block(field, keys, lift, n, false, false, sym, bass);
    // The direct and gradient terms exclude self drive. The model adds
    // a separate .385 contribution for unresolved local modes. Compare
    // both paths at the first sample, before any modal ringing.
    const float local = sym[0];
    bank.reset();
    std::fill_n(sym, n, 0.f);
    std::fill_n(bass, n, 0.f);
    field.local[48][0] = 0;
    bank.block(field, keys, lift, n, false, false, sym, bass);
    require(sym[0] > 0 && std::abs(local / sym[0] - .385f / 1.18f) < 1.e-6f,
            "separate local and remote drives");
    bank.reset();
    field.reset(n);
    std::fill_n(sym, n, 0.f);
    std::fill_n(bass, n, 0.f);
    bank.block(field, keys, lift, n, false, false, sym, bass);
    for (float f : sym)
        require(f == 0, "receiver reset");
}

void actionNoise() {
    // Follow the pre-existing sequence one sample at a time, including
    // prefixes crossing the render quantum and the four-second window.
    std::uint32_t state = 12345;
    int frame = 0;
    for (int at : {0, 1, 2, 63, 64, 255, 256, 257, 192000, 432000, 1920001}) {
        while (frame < at) {
            state = 1664525u * state + 1013904223u;
            ++frame;
        }
        require(Action::noiseStateAt(at) == state, "action noise prefix", 0, at);
        require(Action::noiseStateAt((1ULL << 32) + at) == state, "action noise wrap", 0, at);
    }
}

void receiverSleep() {
    constexpr int k = 0;
    std::array<Damper, 88> keys{};
    Receivers bank(48000, 1.f / 48000);
    auto &damper = bank.receiver[k];
    auto &mode = bank.sympathetic[k][0];
    auto play = [&](float velocity, bool split) {
        bank.reset();
        damper.asleep = false;
        mode.v = _mm_set_ss(velocity);
        BridgeField field;
        float lift[8]{};
        lift[7] = 1;
        std::array<float, 8> sym{}, bass{};
        // A later lift must not prevent retirement on sample zero.
        constexpr float drive = 1.e-8f;
        if (split) {
            bank.block(field, keys, lift, 7, false, false, sym.data(), bass.data(), true);
            require(damper.asleep == (velocity < 1.e-12f), "receiver sleep threshold");
            field.common[0] = drive;
            bank.block(field, keys, lift + 7, 1, true, false, sym.data() + 7, bass.data() + 7, false);
        } else {
            field.common[7] = drive;
            bank.block(field, keys, lift, 8, true, false, sym.data(), bass.data(), true);
        }
        for (int i = 0; i < 7; ++i)
            require((sym[i] == 0) == (velocity < 1.e-12f), "receiver prefix before rail lift", k, i);
        require(!damper.asleep && _mm_cvtss_f32(mode.v) > 0, "rail did not wake receiver");
        return std::array{sym, bass};
    };
    const auto quiet = play(0, false);
    for (float v : {.9e-12f, 1.1e-12f}) {
        const auto whole = play(v, false);
        require(whole == play(v, true), "receiver changed across 7+1 split");
        require((whole[0][7] == quiet[0][7]) == (v < 1.e-12f), "residual after receiver wake");
    }

    BridgeField field;
    float lift{}, sym{}, bass{};
    bank.reset();
    damper.asleep = false;
    mode.v = _mm_set_ss(.9e-12f);
    bank.block(field, keys, &lift, 1, false, false, &sym, &bass, false);
    require(!damper.asleep && sym > 0, "receiver slept between checkpoints");

    bank.stop(k);
    require(damper.asleep && _mm_cvtss_f32(mode.v) == 0, "receiver stop");
    bank.arm(k, 1.f); // Released before the first sample, still in flight.
    field.common[0] = 1;
    sym = bass = 0;
    bank.block(field, keys, &lift, 1, false, false, &sym, &bass, true);
    require(!damper.asleep && sym > 0, "stopped receiver failed to rearm");
}
} // namespace

int main() {
    contact();
    calibration();
    hardware();
    actionNoise();
    receivers();
    receiverSleep();
}
