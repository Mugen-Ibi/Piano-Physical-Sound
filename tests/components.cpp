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

void guidedReturn() {
    // Independent time-domain check of the moving gap, the bridge aperture
    // used for sympathetic drive, and the first impulse delivered to the case.
    constexpr int midi = 60, index = midi - 21, n = BridgeField::frames;
    constexpr double fall = .025 - .012 * (midi - 21) / 87.;
    float previous = .05f;
    for (int v = 1; v <= 64; ++v) {
        const float delay = returnDelay(v);
        require(delay >= 0 && delay < previous, "non-monotonic return", midi, v);
        previous = delay;
    }
    require(previous == 0, "free return at 64");
    for (int rate : {44100, 48000, 96000}) {
        const float dt = 1.f / rate;
        for (int v : {64, 32, 1}) {
            const double duration = fall + .045 * std::pow((64 - v) / 63., 1.5);
            DamperReturn box;
            box.init(dt);
            box.arm(midi, 2);
            auto &flight = box.flights[index];
            const float initial = _mm_cvtss_f32(flight.impulse);
            Receivers bank(rate, dt);
            auto &state = bank.receiver[index];
            std::array<Damper, 88> keys{};
            auto &finger = keys[index].finger;
            if (v != 64)
                finger.guide(returnDelay(v), state.step, dt);
            // No extra settling even if released on the launch sample.
            float a = damperLift(2), b = a;
            auto shortStroke = finger;
            while (a > 1) {
                damperHeight(a, state.step, false);
                shortStroke.advance(b, state.step, false);
                require(a == b, "stretched damper settling", midi, v);
            }
            // Landing of a key tail takes 36 ms plus the finger delay.
            // By then the finger cannot support a released latch, even
            // when a loud note was released at the instant of launch.
            shortStroke = finger;
            a = b = damperLift(2);
            for (int i = 0; i < rate * (.037 + returnDelay(v)); ++i) {
                damperHeight(a, state.step, true);
                shortStroke.advance(b, state.step, true);
            }
            // The lever itself may still be settling at this time.
            require(!shortStroke.support && b == a, "return delayed by launch settling", rate, v);
            while (a > 0) {
                damperHeight(a, state.step, false);
                shortStroke.advance(b, state.step, false);
                require(b == a, "lever did not fall freely after key return", rate, v);
            }
            state.remaining = flight.remaining = 1;
            BridgeField field;
            float lift[n]{};
            int contacts = 0;
            for (int at = 0; at < rate / 12; at += n) {
                field.contact.fill(1);
                float sym[n]{}, bass[n]{};
                box.collect(keys, lift, n);
                bank.block(field, keys, lift, n, false, false, sym, bass);
                for (int i = 0; i < n; ++i) {
                    const double t = (at + i + 1) / (rate * duration);
                    const double gap = std::max(0., 1 - t * t);
                    require(std::abs(field.contact[i] * 68 / .036 - gap) < .0005,
                            "receiver aperture", midi, v);
                    const float energy = _mm_cvtss_f32(box.energy[i]);
                    if (energy > 0) {
                        ++contacts;
                        require(std::abs(at + i + 1 - rate * duration) < 2 &&
                                std::abs(std::sqrt(energy) / initial - fall / duration) < .0001,
                                "damper landing time or impulse", midi, v);
                    }
                }
                const double expected = std::max(0., 1 - (at + n) / (rate * duration));
                require(std::abs(state.remaining - expected) < .00025 && state.remaining == flight.remaining,
                        "receiver and case travel", midi, v);
            }
            require(contacts == 1 && !state.remaining && !finger.support, "damper did not seat once", midi, v);
        }
    }

    // Move sostenuto-up one sample at a time through the crossing of
    // finger and freely falling lever. A last-frame test used to switch
    // this impulse from 30% to 100% in one sample.
    for (int rate : {44100, 48000, 96000}) {
        const float dt = 1.f / rate;
        const int center = int(std::lround(.045 * rate));
        float prev = 0;
        const int first = center - int(std::ceil(.004 * rate));
        for (int offset = first; offset < center + 8; ++offset) {
            DamperReturn box;
            box.init(dt);
            box.arm(midi, 2);
            auto &flight = box.flights[index];
            flight.remaining = 1;
            const float initial = _mm_cvtss_f32(flight.impulse);
            std::array<Damper, 88> keys{};
            auto &finger = keys[index].finger;
            finger.guide(returnDelay(1), flight.step, dt);
            float remaining = 1;
            for (int i = 0; i < offset; ++i)
                finger.advance(remaining, flight.step, true);
            float lift[n]{}, value = 0;
            for (int j = 0; flight.remaining > 0 && j < rate / 20; j += n) {
                box.collect(keys, lift, n);
                for (int i = 0; i < n; ++i) {
                    finger.advance(remaining, flight.step, false);
                    value += std::sqrt(_mm_cvtss_f32(box.energy[i])) / initial;
                }
            }
            require(value >= .30f && value <= 1.0001f, "latch return range", rate, offset);
            if (offset == first)
                require(value < .31f, "latch missed guiding finger", rate, offset);
            else
                require(std::abs(value - prev) < .03f, "latch impulse jumps", rate, offset);
            prev = value;
        }
        require(std::abs(prev - 1.f) < .0001f, "late latch must fall freely", rate);
    }

    // A retreating sustain rail can just graze the lever. Move pedal-up
    // through that point one sample at a time. Compare total squared
    // drive, since a given budget can be spent in several small taps.
    for (auto [v, cc, first, last] : {std::array{1, 96, 320, 620}, {1, 64, 1940, 2190},
                                     {63, 64, 555, 640}, {64, 64, 530, 660}, {0, 96, 0, 300}}) {
        constexpr float dt = 1.f / 48000;
        float previousEnergy = -1;
        for (int offset = first; offset <= last; ++offset) {
            DamperReturn box;
            box.init(dt);
            box.arm(midi, 2);
            auto &flight = box.flights[index];
            flight.remaining = 1;
            flight.impulse = _mm_set1_ps(1);
            std::array<Damper, 88> keys{};
            auto &finger = keys[index].finger;
            if (const float delay = returnDelay(v); delay > 0)
                finger.guide(delay, flight.step, dt);
            float remaining = 1, energy = 0;
            Pedals pedal;
            pedal.pedal = pedal.railDepth = cc / 127.f;
            for (int at = 0; flight.remaining > 0 && at < 4096;) {
                if (at == offset) pedal.pedal = 0;
                const int block = at < offset ? std::min(n, offset - at) : n;
                float lift[n], mechanical[n];
                pedal.advance(block, dt, lift, mechanical);
                box.collect(keys, lift, block);
                for (int i = 0; i < block; ++i) {
                    finger.advance(remaining, flight.step, false);
                    energy += _mm_cvtss_f32(box.energy[i]);
                }
                at += block;
            }
            require(!flight.remaining && flight.transferred == 1 && energy >= 0 && energy <= 1.00001f,
                    "rail return impulse budget", cc, offset);
            require(previousEnergy < 0 || std::abs(previousEnergy - energy) < .035f,
                    "moving rail grazed then lost whole impulse", cc, offset);
            previousEnergy = energy;
        }
    }

    // Two tails in one chord, plus a third caught before its return.
    Action action(48000, 1.f / 48000);
    for (int k : {89, 90, 91}) {
        action.strike(k, 2);
        action.release(k, 1, returnDelay(k == 90 ? 64 : 1));
    }
    action.strike(91, 2);
    using Mask = Keybed::Mask;
    for (int at = 0; at < 4096; at += n) {
        Mask events[n]{};
        action.bed.collect(events, n);
        for (int i = 0; i < n; ++i) {
            const int key = at + i == 1728 ? 90 : at + i == 3888 ? 89 : 0;
            const Mask expected = key ? Mask(1) << (key - Keybed::start) : 0;
            require(events[i] == expected, "key tail timing or cancellation", key, at + i);
        }
    }
    const float slow = -action.bed.settle(89, .002f);
    require(std::abs(slow / (.002f * .84f) - 36.f / 81) < .00001f, "key tail speed");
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
    guidedReturn();
    actionNoise();
    receivers();
    receiverSleep();
}
